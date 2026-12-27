"""Static previews only. Original bytes are sent only on an explicit file action."""
import io,math,threading,re
from pathlib import Path
from PIL import Image,ImageOps
from native_bridge import BridgeFault
pdf_lock=threading.Lock()

def check(test,why='OUTPUT_FORMAT'):
    if not test:raise BridgeFault(why)

def flat(pic):
    if pic.mode in ('RGBA','LA','P') or 'transparency' in pic.info:
        rgba=pic.convert('RGBA')
        page=Image.new('RGB',pic.size,'white');page.paste(rgba,mask=rgba.getchannel('A'));return page
    return pic.convert('RGB')

def jpeg(pic,quality):
    buf=io.BytesIO();pic.save(buf,'JPEG',quality=quality)
    return buf.getvalue()

def vector(raw,edge):
    from defusedxml import ElementTree as xml
    import resvg_py
    text=raw.decode('utf-8-sig')
    check(len(text)<3000000,'OUTPUT_LARGE')
    root=xml.fromstring(text,forbid_dtd=True,forbid_entities=True,forbid_external=True)
    check(root.tag.rsplit('}',1)[-1]=='svg')
    for i,node in enumerate(root.iter()):
        check(i<30000,'OUTPUT_LARGE')
        tag=node.tag.rsplit('}',1)[-1].lower()
        check(tag not in ('script','foreignobject','image','feimage','iframe','audio','video','animate','set','filter'))
        for k,v in node.attrib.items():
            key=k.rsplit('}',1)[-1].lower()
            check(not key.startswith('on') and not (key in ('href','src') and not v.startswith('#')))
        css=' '.join(node.attrib.values())+' '+(node.text or '')
        check(not re.search(r'url\s*\(\s*(?!#)|@import|@font-face|\\',css,re.I))
    output=resvg_py.svg_to_bytes(svg_string=text,width=edge,height=edge,log_information=False)
    return Image.open(io.BytesIO(output))

def pdf_page(fp,page):
    import pypdfium2 as pdfium
    with pdf_lock:
        doc=pdfium.PdfDocument(fp)
        try:
            count=len(doc)
            check(0<=page<count,'OUTPUT_PAGE')
            current=doc[page]
            try:
                w,h=current.get_size()
                check(math.isfinite(w+h) and min(w,h)>0 and max(w,h)<100000)
                bmp=current.render(scale=min(3,2020/max(w,h)),draw_annots=False)
                try:return jpeg(flat(bmp.to_pil()),90),count
                finally:bmp.close()
            finally:current.close()
        finally:doc.close()

def render(stream,n,name,kind,mode,page):
    try:
        if mode=='text' and kind=='text':
            raw=stream.read(512000)
            for codec in (['utf-16'] if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else ['utf-8-sig','gb18030']):
                try:
                    text=raw.decode(codec);break
                except UnicodeDecodeError:text=None
            if text is None:text=raw.decode('utf-8',errors='replace')
            check('\0' not in text)
            if n>len(raw):text+='\n\n〔预览已截断，请保存原文件查看全文〕'
            return text.encode('utf-8'),'text/plain; charset=utf-8',{}
        if mode=='page' and kind=='pdf':
            check(n<=128_000_000,'OUTPUT_LARGE')
            raw,count=pdf_page(stream,page)
            return raw,'image/jpeg',{'X-Page-Count':str(count)}
        check(mode in ('thumb','view') and kind=='image')
        check(n<=96000000,'OUTPUT_LARGE')
        edge=640 if mode=='thumb' else 3000
        if name.lower().endswith('.svg'):
            check(n<=3_000_000,'OUTPUT_LARGE')
            pic=vector(stream.read(),edge)
        else:
            pic=Image.open(stream,formats=['PNG','JPEG','WEBP','BMP','GIF','TIFF','AVIF'])
        with pic:
            w,h=pic.size;check(w*h<=56000000,'OUTPUT_LARGE')
            pic.draft('RGB',(edge,edge));pic.thumbnail((edge,edge))
            result=flat(ImageOps.exif_transpose(pic))
            return jpeg(result,82 if mode=='thumb' else 94),'image/jpeg',{'X-Pixels':str(w)+' × '+str(h)}
    except BridgeFault:raise
    except Exception:raise BridgeFault('OUTPUT_FORMAT') from None
