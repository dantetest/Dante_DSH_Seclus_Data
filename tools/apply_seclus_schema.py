# -*- coding: utf-8 -*-
from pathlib import Path
import json,re,html
ROOT=Path(r"D:\DSH_DESKTOP_WORKSPACE\V3_APP")
WEB=ROOT/"app"/"web"
BASE="https://seclus.blctek.com"
ORG_ID=BASE+"/#organization"
SITE_ID=BASE+"/#website"
APP_ID=BASE+"/#software"
PAGES={
 "en/index.html":"/en/",
 "en/what_is.html":"/en/what-is",
 "en/what_is_two_exits.html":"/en/what-is/two-exits",
 "en/what_is_rename_vs_redact.html":"/en/what-is/rename-vs-redact",
 "en/what_is_ai_on_renamed.html":"/en/what-is/ai-on-renamed",
 "en/what_is_file_upload.html":"/en/what-is/file-upload",
 "en/faq.html":"/en/faq",
 "en/pricing.html":"/en/pricing",
 "en/download.html":"/en/download",
 "en/security.html":"/en/security",
 "en/compare.html":"/en/compare",
 "en/support_matrix.html":"/en/support-matrix",
 "en/docs.html":"/en/docs",
 "en/cases.html":"/en/cases",
 "en/changelog.html":"/en/changelog",
 "en/restore.html":"/en/restore",
 "en/license.html":"/en/license",
 "en/privacy.html":"/en/privacy",
 "en/eula.html":"/en/eula",
 "en/for_lawyers.html":"/en/for/lawyers",
 "en/for_medical.html":"/en/for/medical",
 "en/for_geo.html":"/en/for/geo",
}
CRUMB={
 "/en/what-is":("What is Seclus Data","/en/what-is"),
 "/en/what-is/two-exits":("Two exits","/en/what-is/two-exits"),
 "/en/what-is/rename-vs-redact":("Rename vs black-bar","/en/what-is/rename-vs-redact"),
 "/en/what-is/ai-on-renamed":("AI on rename copies","/en/what-is/ai-on-renamed"),
 "/en/what-is/file-upload":("Are files uploaded","/en/what-is/file-upload"),
 "/en/faq":("FAQ","/en/faq"),
 "/en/pricing":("Pricing","/en/pricing"),
 "/en/download":("Download","/en/download"),
 "/en/security":("Security","/en/security"),
 "/en/compare":("Compare","/en/compare"),
 "/en/support-matrix":("Support matrix","/en/support-matrix"),
 "/en/docs":("Docs","/en/docs"),
 "/en/cases":("Cases","/en/cases"),
 "/en/changelog":("Changelog","/en/changelog"),
 "/en/restore":("Restore","/en/restore"),
 "/en/license":("License","/en/license"),
 "/en/privacy":("Privacy","/en/privacy"),
 "/en/eula":("EULA","/en/eula"),
 "/en/for/lawyers":("For lawyers","/en/for/lawyers"),
 "/en/for/medical":("For medical","/en/for/medical"),
 "/en/for/geo":("For geospatial","/en/for/geo"),
}
FAQ=[
("What is Seclus Data?","On-device file redaction software for Windows: names, ID numbers and account numbers in contracts, medical records and reports are replaced or blacked out on your machine, and the processed version is then handed to AI or to a counterparty. Files are not uploaded; a local stdio MCP with 16 tools is included."),
("Are files uploaded to a server?","No. The processing engine only listens on 127.0.0.1 or runs over local stdio — no outbound calls, no file uploads, no usage telemetry; temporary copies are cleaned up on exit. The processing path makes zero outbound requests. Network access only happens when checking for updates, downloading updates and on the purchase page, and never includes file content."),
("Can text inside scans and images be recognised?","Yes. Scans go through offline OCR first, then the text rules; images are checked for faces, 11 ID-document types, QR codes / barcodes and red seals, and EXIF / GPS is stripped. OCR takes about 2.1 seconds per page. Handwriting, low-resolution and heavily skewed scans may be missed and need human review."),
("Can you guarantee 100% detection?","No, and we do not make that claim. Strong profiles, handwriting, low-resolution scans, occlusion, views through windows and mirror reflections can all be missed. Low-confidence items go to “to confirm”, and every output is re-checked before export. For important files, review page by page; use manual region marking or full-image blackout for anything missed."),
("What is the difference between a rename copy and a black-bar copy?","A rename copy replaces sensitive values with reversible aliases and keeps layout and semantics, so it suits AI reading. A black-bar copy is a destructive rewrite with no text under the bars; it cannot be restored, so it suits external delivery. Both exits re-check the output before export and block it if original text remains."),
("How is a rename copy restored?","Import the file the AI returned on the restore page; aliases are mapped back to real names using the mapping saved at export, with support for Word, Excel, PowerPoint, the PDF text layer and image OCR. The mapping vault is stored only on your machine. Restore reports may contain real values — do not send them back to the cloud."),
("Can a PDF be recovered after blacking out?","A black-bar copy is a true deletion: the text layer is removed and the page is rewritten, so copy-paste yields nothing and normal recovery is not possible. To check whether a PDF is truly blacked out, copy from the blacked-out area and see whether text comes out, then check document properties and attachments for leftovers."),
("Which file formats are supported?","PDF (including OCR), Word .docx, Excel .xlsx / .xlsm, images, ortho TIF, TXT / CSV / TSV. OBJ / PLY / GLB / STL get limited cleanup only: text cleanup and OBJ / PLY vertex translation, not textures or the main oblique-photography products. Legacy Office formats, whole archives and .pptx are not supported."),
("Are PDF attachments, comments and forms processed?","PDF attachments, comments, forms and JavaScript are stripped by default, and the output is re-checked before export; leftovers trigger a warning or a block. If you explicitly choose to keep attachments, the system writes a warning and you are responsible for what is retained."),
("Which sensitive information is detected automatically?","Text entities such as names, ID numbers, mobile numbers, addresses, bank account numbers, amounts, case numbers, medical record numbers, courier numbers, VIN, IMEI / SN and MAC / IP; faces, 11 ID-document types, QR codes / barcodes and red seals; plus file metadata (author, GPS, EXIF). 8 rule packs and 114 rules on your machine."),
]
ORG={"@type":"Organization","@id":ORG_ID,"name":"Seclus Data","url":BASE+"/en/","logo":BASE+"/og.png","description":"Seclus Data is Windows on-device file redaction software; files are processed locally, not uploaded."}
SITE={"@type":"WebSite","@id":SITE_ID,"url":BASE+"/en/","name":"Seclus Data","inLanguage":"en","publisher":{"@id":ORG_ID}}
APP={"@type":"SoftwareApplication","@id":APP_ID,"name":"Seclus Data","applicationCategory":"BusinessApplication","operatingSystem":"Windows 10, Windows 11","description":"On-device document redaction: contracts, medical records, reports, scans and images are processed locally; rename copies can be restored locally, black-bar copies are irreversible.","url":BASE+"/en/","offers":{"@type":"AggregateOffer","lowPrice":"149","highPrice":"499","priceCurrency":"USD","url":BASE+"/en/pricing"},"publisher":{"@id":ORG_ID}}
def get(pat,text):
    m=re.search(pat,text,re.S); return html.unescape(m.group(1)).strip() if m else ""
for fn,path in PAGES.items():
    p=WEB/fn
    if not p.exists(): print("MISSING",fn); continue
    t=p.read_text(encoding="utf-8")
    t=re.sub(r'\n<script type="application/ld\+json" data-seclus-schema="auto">.*?</script>',"",t,flags=re.S)
    title=get(r"<title[^>]*>(.*?)</title>",t); desc=get(r'<meta name="description" content="([^"]*)"',t)
    url=get(r'<link rel="canonical" href="([^"]+)"',t) or BASE+path
    graph=[ORG,SITE,APP]
    wp={"@type":"WebPage","@id":url+"#webpage","url":url,"name":title,"description":desc,"inLanguage":"en","isPartOf":{"@id":SITE_ID},"about":{"@id":APP_ID}}
    graph.append(wp)
    if path!="/en/":
        name,loc=CRUMB.get(path,(title,path))
        cid=url+"#breadcrumb"
        items=[{"@type":"ListItem","position":1,"name":"Home","item":BASE+"/en/"}]
        if path.startswith("/en/what-is/") and path!="/en/what-is":
            items.append({"@type":"ListItem","position":2,"name":"What is Seclus Data","item":BASE+"/en/what-is"})
            items.append({"@type":"ListItem","position":3,"name":name,"item":url})
        else:
            items.append({"@type":"ListItem","position":2,"name":name,"item":url})
        wp["breadcrumb"]={"@id":cid}
        graph.append({"@type":"BreadcrumbList","@id":cid,"itemListElement":items})
    if path=="/en/faq":
        fid=url+"#faq"
        graph.append({"@type":"FAQPage","@id":fid,"url":url,"name":title,"mainEntity":[{"@type":"Question","name":q,"acceptedAnswer":{"@type":"Answer","text":a}} for q,a in FAQ],"isPartOf":{"@id":SITE_ID}})
        wp["mainEntity"]={"@id":fid}
    script='\n<script type="application/ld+json" data-seclus-schema="auto">'+json.dumps({"@context":"https://schema.org","@graph":graph},ensure_ascii=False,separators=(",",":"))+"</script>"
    t=t.replace("</head>",script+"\n</head>",1)
    p.write_text(t,encoding="utf-8")
    print("schema",fn)
print("done")
