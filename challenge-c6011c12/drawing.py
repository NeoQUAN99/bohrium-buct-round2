"""Constrained SVG operations and rendered evidence. Pillow + one real SVG renderer."""
import base64
import copy
import hashlib
import io
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageChops, ImageFont

SVG="http://www.w3.org/2000/svg"
ET.register_namespace("",SVG)
ET.register_namespace("xlink","http://www.w3.org/1999/xlink")
ALLOWED=set("fill stroke stroke-width stroke-linecap stroke-linejoin stroke-dasharray font-family font-size font-weight font-style letter-spacing color opacity fill-opacity stroke-opacity".split())
GEOMETRY=set("path rect ellipse circle line polygon polyline image use".split())


def tag(node):
    return node.tag.split("}")[-1]


def check(value,why):
    if not value:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def xml(node):
    return ET.tostring(node,encoding="utf-8")


def index(root,auto=False):
    nodes={}
    for n in root.iter():
        key=n.get("id")
        if key is not None:
            check(key and key not in nodes,f"duplicate/empty id {key}")
            nodes[key]=n
    if auto:
        for i,n in enumerate(root.iter()):
            if not n.get("id") and tag(n) in GEOMETRY|{"text","g"}:
                k=f"auto-{i}"
                while k in nodes:k+="-"
                n.set("id",k)
                nodes[k]=n
    return nodes


def safe(root):
    check(root.tag=="{"+SVG+"}svg","expected SVG namespace")
    for n in root.iter():
        check(tag(n) not in {"script","foreignObject","animate","animateTransform","set"},"static SVG only")
        for k,v in n.attrib.items():
            check(not k.split("}")[-1].lower().startswith("on"),"event attribute")
            if k.split("}")[-1]=="href":
                check(v.startswith(("#","data:image/png;base64,","data:image/jpeg;base64,","data:image/svg+xml;base64,")),
                      "unresolved image: embed authorized local files before render")
        content=" ".join(n.attrib.values())+((n.text or "") if tag(n)=="style" else "")
        check("@import" not in content.lower() and not re.search(r"""url\(\s*['"]?(?![#'"])""",content,re.I),"external CSS resource")


def parse(path):
    data=Path(path).read_bytes()
    check(b"<!ENTITY" not in data.upper(),"entities unsupported")
    root=ET.fromstring(data)
    check(root.tag=="{"+SVG+"}svg","expected SVG root")
    return root


def declarations(node,styles):
    check(set(styles)<=ALLOWED,"forbidden geometry or style property")
    parts=[d.strip() for d in node.get("style","").split(";") if d.strip()]
    keep=[p for p in parts if p.partition(":")[0].strip().lower() not in styles]
    for k,v in styles.items():
        s=str(v).strip()
        check(s and not re.search(r"[;{}!<>]|url\s*\(",s,re.I),"invalid style value")
        if k=="opacity":check(0<float(s)<=1,"invisible opacity")
        if k=="font-size":check(float(s.removesuffix("px").removesuffix("pt"))>0,"bad font size")
        node.set(k,s)
        keep.append(f"{k}:{s}")
    if styles:node.set("style",";".join(keep))


def specified(n):
    names=set(n.attrib)
    names.update(field.partition(":")[0].strip().lower() for field in n.get("style","").split(";"))
    return names


def check_group(node,style):
    inherited=set(style)-{"opacity"}
    for child in list(node.iter())[1:]:
        if tag(child) in {"title","desc","metadata"}:continue
        conflicts=inherited & specified(child)
        check(not conflicts,f"{node.get('id')}: child controls {sorted(conflicts)}; target painted leaves individually")


def glyphs(path,family,text,face=0):
    font=ImageFont.truetype(str(path),48,index=face)
    name=font.getname()[0]
    check(name.casefold()==family.split(",")[0].strip(" '\"").casefold(),
          "font family does not match selected font file: "+name)
    def signature(ch):
        m=font.getmask(ch)
        return m.size,bytes(m)
    missing=signature(chr(0x378))
    bad=sorted(c for c in set(text) if not c.isspace() and signature(c)==missing)
    check(not bad,"missing glyph "+repr(bad))
    return name


def install(node,path,box):
    """Keep the outer ID, transformation and local viewport of one dedicated icon."""
    data=path.read_bytes()
    if path.suffix.lower()==".svg":
        art=parse(path)
        safe(art)
        index(art)
        mime="image/svg+xml"
    else:
        with Image.open(path) as im:
            check(im.format in ("PNG","JPEG"),"only SVG, PNG, JPEG assets")
            mime=Image.MIME[im.format]
            im.verify()
    uri="data:"+mime+";base64,"+base64.b64encode(data).decode()
    if tag(node)=="image":
        check(box is None,"image slot uses existing geometry")
        leaf=node
    else:
        check(tag(node)=="g" and box and len(box)==4,"need dedicated image or icon group with slot [x,y,w,h]")
        check(not any(tag(n) in {"text","textPath","marker","defs","a"} or n.get("marker-end") or
                      n.get("marker-start") for n in node.iter()),"icon group contains protected content")
        x,y,w,h=box
        check(w>0 and h>0,"invalid slot")
        for child in list(node):
            if tag(child) not in ("title","desc"):node.remove(child)
        leaf=ET.SubElement(node,"{"+SVG+"}image",dict(x=str(x),y=str(y),width=str(w),height=str(h)))
    leaf.set("href",uri)
    leaf.set("{http://www.w3.org/1999/xlink}href",uri)
    leaf.set("preserveAspectRatio","xMidYMid meet")
    return sha(data)


def render(root):
    data=xml(root)
    try:
        import resvg_py
    except ImportError:
        try:
            import cairosvg
        except (ImportError,OSError):
            if shutil.which("rsvg-convert"):
                cmd=["rsvg-convert","-f","png"]
            elif shutil.which("inkscape"):
                cmd=["inkscape","--pipe","--export-type=png","--export-filename=-"]
            else:
                raise ValueError("need resvg_py, CairoSVG, rsvg-convert or Inkscape")
            png=subprocess.run(cmd,input=data,capture_output=True,timeout=35,check=True).stdout
            engine=cmd[0]
        else:
            png=cairosvg.svg2png(bytestring=data)
            engine="cairosvg"
    else:
        plain=b"<text" not in data and b"image/svg+xml" not in data
        png=resvg_py.svg_to_bytes(svg_string=data.decode(),skip_system_fonts=plain)
        engine="resvg_py"
    with Image.open(io.BytesIO(png)) as im:
        im.load()
        return im.convert("RGBA"),engine


def diff(a,b):
    check(a.size==b.size,"canvas dimensions changed")
    bands=ImageChops.difference(a,b).split()
    m=bands[0]
    for band in bands[1:]:m=ImageChops.lighter(m,band)
    return m


def visible(root,actual,node):
    # Measure this object's contribution on the final composited page.
    attrs=dict(node.attrib)
    node.set("style",(node.get("style","").rstrip(";")+";display:none").lstrip(";"))
    node.set("display","none")
    try:
        hidden,_=render(root)
    finally:
        node.attrib.clear()
        node.attrib.update(attrs)
    return diff(actual,hidden),hidden


def contained(box,bounds):
    x,y,r,b=box
    i,j,s,t=bounds
    return x<=i<s<=r and y<=j<t<=b


def isolated(root,key):
    """Measure intended ink without neighbouring objects or a clipping ancestor."""
    single=copy.deepcopy(root)
    node=index(single)[key]
    parents={c:p for p in single.iter() for c in p}
    chain=[node]
    while chain[-1] in parents:
        child=chain[-1]
        parent=parents[child]
        for other in list(parent):
            if other is not child and tag(other) not in {"defs","style","clipPath","mask","symbol","marker","linearGradient","radialGradient","pattern"}:
                other.set("display","none")
                other.set("style",(other.get("style","").rstrip(";")+";display:none").lstrip(";"))
        chain.append(parent)
    for current in chain:
        for attr in ("clip-path","mask"):
            current.attrib.pop(attr,None)
        current.set("style",(current.get("style","").rstrip(";")+";clip-path:none;mask:none").lstrip(";"))
    return render(single)[0]


class FitError(ValueError):
    def __init__(self,item,detail):
        self.role=item["role"]
        super().__init__(f"{item['id']}: {detail}")


def ink_check(root,item,mask,hidden):
    key=item["id"]
    art=isolated(root,key)
    ink=art.getchannel("A")
    check(mask.size==ink.size,f"{key}: unstable viewport")
    # Exclude faint antialiasing. For assets, white interiors may match the canvas.
    core=ink.point(lambda p:255 if p>=96 else 0)
    if not core.getbbox():
        core=ink.point(lambda p:255 if p else 0)
    box=core.getbbox()
    check(box,f"{key}: no isolated ink")
    seen=mask.point(lambda p:255 if p>=2 else 0)
    if "asset_sha256" in item:
        # The renderer may leave transparent margins or paint white-on-white.
        # Test only pixels the standalone icon should visibly add to this background.
        want=diff(Image.alpha_composite(hidden,art),hidden)
        core=want.point(lambda p:255 if p>=24 else 0)
        lost=ImageChops.subtract(core,seen).histogram()[255]
        total=core.histogram()[255]
        check(lost<=max(1,total*0.005),f"{key}: occluded asset ({lost}/{total} contrasting pixels)")
    else:
        lost=ImageChops.subtract(core,seen).histogram()[255]
        total=core.histogram()[255]
        if lost>max(1,total*0.005):
            raise FitError(item,f"occluded or low contrast text ({lost}/{total} core pixels)")
    return box


def audit(path,expected,items,original=None,protected=()):
    root=parse(path)
    check(xml(root)==expected,"serialized SVG differs from checked tree")
    nodes=index(root)
    safe(root)
    image,engine=render(root)
    check(image.getbbox(),"blank preview")
    if original is not None:
        base,_=render(original)
        delta=diff(image,base)
        for box in protected:
            check(contained((0,0,*image.size),box) and not delta.crop(box).getbbox(),
                  f"protected pixels changed at {box}")
    labels=[]
    for item in items:
        key=item["id"]
        obj=nodes[key]
        if "asset_sha256" in item:
            leaf=obj if tag(obj)=="image" else obj.find("{"+SVG+"}image")
            payload=base64.b64decode(leaf.get("href").split(",",1)[1],validate=True)
            check(sha(payload)==item["asset_sha256"],f"{key}: wrong embedded asset")
        if "text" in item:
            check("".join(obj.itertext())==item["text"],f"{key}: incorrect label")
        mask,hidden=visible(root,image,obj)
        bounds=mask.getbbox()
        check(bounds,f"{key}: invisible, identical to background, or unsupported by renderer")
        item["visible_bounds"]=bounds
        if "bounds" in item:
            check(contained((0,0,*image.size),item["bounds"]),f"{key}: invalid bounds")
            if not contained(item["bounds"],bounds):
                raise FitError(item,"rendered outside allowed bounds")
        if tag(obj)=="text" or "asset_sha256" in item:
            item["isolated_bounds"]=ink_check(root,item,mask,hidden)
            if tag(obj)=="text":
                if not (0<bounds[0] and 0<bounds[1] and bounds[2]<image.width and bounds[3]<image.height):
                    raise FitError(item,"possible clipped text at canvas edge")
            for box in protected:
                if mask.crop(box).getbbox():raise FitError(item,"overlaps protected area")
            if tag(obj)=="text":
                for other,bb in labels:
                    if max(bounds[0],bb[0])<min(bounds[2],bb[2]) and max(bounds[1],bb[1])<min(bounds[3],bb[3]):
                        raise FitError(item,f"label bounds overlap: {key}, {other}")
                labels.append((key,bounds))
    return image,engine
