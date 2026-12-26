"""Build editable slides on supplied layouts, or apply localized edits to a deck."""
import argparse
import io
import json
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Pt

EMU_PER_INCH=914400


def clear_slides(prs):
    # Drop only slide relationships from the template copy; preserve all masters and layouts.
    for entry in list(prs.slides._sldIdLst):
        prs.part.drop_rel(entry.rId)
        prs.slides._sldIdLst.remove(entry)


def choose_layout(prs, spec):
    master=prs.slide_masters[spec.get("master",0)]
    if "layout_index" in spec:
        return master.slide_layouts[spec["layout_index"]]
    matches=[layout for layout in master.slide_layouts if layout.name==spec["layout"]]
    if len(matches)!=1:
        raise ValueError("Specify an unambiguous layout name or index from inventory")
    return matches[0]


def text_frame(frame, items):
    frame.clear()
    frame.word_wrap=True
    for i,item in enumerate(items):
        if isinstance(item,str):
            item={"text":item}
        p=frame.paragraphs[0] if i==0 else frame.add_paragraph()
        p.text=item["text"]
        if "size_pt" in item: p.font.size=Pt(item["size_pt"])
        if "level" in item: p.level=item["level"]


def picture(slide, item):
    data=Path(item["file"]).read_bytes()
    with Image.open(io.BytesIO(data)) as im:
        w,h=im.size
        if im.getexif().get(274,1) in {5,6,7,8}:
            raise ValueError("Apply EXIF orientation before placing this picture")
    x,y,W,H=(int(n*EMU_PER_INCH) for n in item["box_inches"])
    if min(W,H)<=0: raise ValueError("Picture box has nonpositive dimensions")
    if "placeholder" in item:
        shape=slide.placeholders[item["placeholder"]]
        shape._element.getparent().remove(shape._element)
    scale=min(W/w,H/h)
    w2,h2=round(w*scale),round(h*scale)
    shape=slide.shapes.add_picture(io.BytesIO(data),x+(W-w2)//2,y+(H-h2)//2,w2,h2)
    shape.name=item.get("name",Path(item["file"]).name)
    if item.get("alt"):
        shape._element.xpath(".//p:cNvPr")[0].set("descr",item["alt"])


def notes(slide, speaker, sources):
    frame=slide.notes_slide.notes_text_frame
    if frame is None:
        raise ValueError("Notes master missing a BODY placeholder")
    frame.text=speaker+"\n\nSources\n"+"\n".join(sources)


def build(prs, plan):
    clear_slides(prs)
    if not plan["slides"]:
        raise ValueError("At least one slide required")
    evidence=[]
    for i,item in enumerate(plan["slides"],1):
        slide=prs.slides.add_slide(choose_layout(prs,item))
        for idx,content in item.get("placeholders",{}).items():
            frame=slide.placeholders[int(idx)].text_frame
            text_frame(frame,content)
        for shape in item.get("text_boxes",[]):
            x,y,w,h=(int(a*EMU_PER_INCH) for a in shape["box_inches"])
            box=slide.shapes.add_textbox(x,y,w,h)
            box.name=shape.get("name",box.name)
            text_frame(box.text_frame,shape["content"])
        for entry in item.get("pictures",[]):
            picture(slide,entry)
        notes(slide,item["notes"],item["sources"])
        evidence.append(dict(slide=i,layout=slide.slide_layout.name,claim=item["claim"],sources=item["sources"],
                             seconds=item["seconds"],original_slides=item.get("original_slides",[])))
    return evidence


def edit(prs, changes):
    evidence=[]
    for item in changes:
        index=int(item["slide"])
        if not 1<=index<=len(prs.slides): raise ValueError("Slide index out of range")
        slide=prs.slides[index-1]
        for change in item.get("edits",[]):
            matches=[shape for shape in slide.shapes if shape.shape_id==change["shape_id"]]
            if len(matches)!=1 or not matches[0].has_text_frame:
                raise ValueError("No editable text shape with supplied id")
            p=matches[0].text_frame.paragraphs[change["paragraph"]]
            old=change["expected"]
            if not old:
                raise ValueError("Expected text must be nonempty")
            if "run" not in change:
                if len(p.runs)!=1 or p.text!=old:
                    raise ValueError("Mixed runs or stale text; edit explicitly by run")
                p.runs[0].text=change["replacement"]
            else:
                run=p.runs[change["run"]]
                if run.text!=old:
                    raise ValueError("Stale run content")
                run.text=change["replacement"]
        if "notes" in item:
            notes(slide,item["notes"],item["sources"])
        evidence.append(dict(slide=index,layout=slide.slide_layout.name,claim=item.get("claim"),
                             sources=item.get("sources",[]),edits=item.get("edits",[])))
    return evidence


def inventory(prs):
    return dict(width_inches=prs.slide_width/EMU_PER_INCH,height_inches=prs.slide_height/EMU_PER_INCH,
                masters=[{"index":i,"layouts":[{"index":j,"name":layout.name,
                    "placeholders":[{"idx":p.placeholder_format.idx,"type":str(p.placeholder_format.type),
                                  "box_inches":[getattr(p,k)/EMU_PER_INCH for k in ("left","top","width","height")]}
                                    for p in layout.placeholders]} for j,layout in enumerate(m.slide_layouts)]}
                         for i,m in enumerate(prs.slide_masters)],
                slides=[{"slide":i,"layout":slide.slide_layout.name,"shapes":[
                    {"id":s.shape_id,"name":s.name,"type":str(s.shape_type),"text":s.text if s.has_text_frame else None}
                    for s in slide.shapes]} for i,slide in enumerate(prs.slides,1)])


def run(source,plan,output):
    prs=Presentation(source)
    evidence=edit(prs,plan["changes"]) if plan.get("mode")=="edit" else build(prs,plan)
    target=output
    prs.save(target)
    reloaded=Presentation(target)
    outside=[]
    for i,slide in enumerate(reloaded.slides,1):
        for s in slide.shapes:
            if None in (s.left,s.top,s.width,s.height):
                continue
            if s.left<0 or s.top<0 or s.left+s.width>reloaded.slide_width or s.top+s.height>reloaded.slide_height:
                outside.append({"slide":i,"shape":s.name})
    return dict(slide_count=len(reloaded.slides),total_seconds=sum(e.get("seconds",0) for e in evidence),
                source_map=evidence,shape_bounds_flags=outside,
                checks=["PPTX reopened","shape bounding boxes checked"],
                render_verified=False)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("plan",type=Path,nargs="?")
    parser.add_argument("target",type=Path,nargs="?")
    a=parser.parse_args()
    if a.plan is None:
        print(json.dumps(inventory(Presentation(a.source)),ensure_ascii=False,indent=2))
    else:
        if a.target is None: parser.error("target is required when plan is provided")
        report=run(a.source,json.loads(a.plan.read_text(encoding="utf-8")),a.target)
        a.target.with_suffix(".evidence.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
