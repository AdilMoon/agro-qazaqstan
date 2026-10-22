import os
from pathlib import Path
from xml.sax.saxutils import escape
from sqlalchemy import select, func
from .config import DATA
from .models import Layer, Feature, AnalysisResult

def report_rows(db,layers):
    rows=[]
    for layer in layers:
        count,area=db.execute(select(func.count(Feature.id),func.coalesce(func.sum(Feature.area_ha),0)).where(Feature.layer_id==layer.id)).one()
        analyses=db.scalars(select(AnalysisResult).where(AnalysisResult.layer_id==layer.id,AnalysisResult.status=='completed').order_by(AnalysisResult.created_at.desc())).all()
        latest={}
        for a in analyses:
            if not a.parameters.get('aoi'): latest.setdefault(a.index_name,a.statistics.get('mean'))
        rows.append([layer.code,layer.name,layer.region,count,round(area,2),latest.get('NDVI',''),latest.get('EVI',''),latest.get('SAVI',''),latest.get('NDWI',''),'DEMO' if layer.demo else layer.metadata_json.get('source','User')])
    return rows

HEADERS=['Code','Layer / Қабат','Region / Өңір','Features','Area (ha)','NDVI','EVI','SAVI','NDWI','Source']

def spreadsheet_value(value):
    if not isinstance(value,str): return value
    import re
    value=re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',value)
    return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value


def build_report(db,report,layers):
    directory=DATA/'reports'; directory.mkdir(exist_ok=True)
    path=directory/f'{report.id}.{report.format}'
    rows=report_rows(db,layers)
    if report.format=='xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
        wb=Workbook(); ws=wb.active; ws.title='Monitoring'
        ws.append([spreadsheet_value(report.title)]); ws.append([spreadsheet_value(report.code)]); ws.append(HEADERS)
        for row in rows:
            # Prevent spreadsheet formula injection from user-provided names.
            ws.append([spreadsheet_value(v) for v in row])
        for cell in ws[3]: cell.font=Font(color='FFFFFF',bold=True); cell.fill=PatternFill('solid',fgColor='0B5D45')
        for i,width in enumerate([32,35,25,14,16,14,14,14,14,24],1): ws.column_dimensions[get_column_letter(i)].width=width
        ws.freeze_panes='C4'; ws.auto_filter.ref=f'A3:J{3+len(rows)}'
        notes=wb.create_sheet('Notes'); notes.append(['Scope','Whole-layer index statistics; AOI analyses are excluded.'])
        notes.column_dimensions['A'].width=20; notes.column_dimensions['B'].width=80
        wb.save(path)
    else:
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        font_candidates=[os.getenv('PDF_FONT',''),str(Path(__file__).resolve().parents[1]/'fonts'/'NotoSans.ttf'),'/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','C:/Windows/Fonts/arial.ttf']
        font_path=next((f for f in font_candidates if f and Path(f).exists()),None)
        if not font_path: raise RuntimeError('Configure PDF_FONT with a Unicode TrueType font')
        pdfmetrics.registerFont(TTFont('AgroUnicode',font_path))
        styles=getSampleStyleSheet()
        for name in ['Title','Normal','Heading2']: styles[name].fontName='AgroUnicode'
        doc=SimpleDocTemplate(str(path),pagesize=landscape(A4),rightMargin=30,leftMargin=30,topMargin=30,bottomMargin=30)
        content=[Paragraph(escape(report.title),styles['Title']),Paragraph(escape(report.code),styles['Normal']),Spacer(1,16)]
        content.append(Paragraph('Қазақстан · Agricultural land monitoring',styles['Normal']))
        content.append(Paragraph('DEMO labels identify synthetic data. Whole-layer statistics only; AOI analyses are excluded. Index classes are indicative thresholds, not validated land-cover classes.',styles['Normal']))
        content.append(Spacer(1,15))
        short_headers=['Layer / Қабат','Region / Өңір','Features','Area (ha)','NDVI','EVI','SAVI','NDWI','Source']
        cells=[[Paragraph(escape(str(c)),styles['Normal']) for c in row] for row in [short_headers]+[r[1:] for r in rows]]
        table=Table(cells,colWidths=[145,105,55,70,50,50,50,50,145],repeatRows=1)
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#D9EFE6')),('GRID',(0,0),(-1,-1),0.3,colors.HexColor('#D7DFDB')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8)]))
        content.append(table); doc.build(content)
    return str(path)
