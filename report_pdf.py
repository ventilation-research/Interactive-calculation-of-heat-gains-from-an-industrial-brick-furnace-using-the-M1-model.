"""Generate printable Russian PDF report for two M1 furnace scenarios."""
from io import BytesIO
from dataclasses import asdict
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from m1_core import calculate, with_parameters

from matplotlib import font_manager
FONT=font_manager.findfont(font_manager.FontProperties(family='DejaVu Sans',weight='normal'))
FONT_BOLD=font_manager.findfont(font_manager.FontProperties(family='DejaVu Sans',weight='bold'))
pdfmetrics.registerFont(TTFont('DejaVu',FONT))
pdfmetrics.registerFont(TTFont('DejaVuBold',FONT_BOLD))

def _plot(ca,cb,ra,rb):
    xx=[ca.gas_temperature-40,ca.gas_temperature-20,ca.gas_temperature,ca.gas_temperature+20,ca.gas_temperature+40]
    xx=[x for x in xx if x>max(ca.air_temperature+ca.inside_door_delta+5, cb.air_temperature+cb.inside_door_delta+5) and x<1060]
    ya=[]; yb=[]
    for t in xx:
        ya.append(calculate(with_parameters(ca,gas_temperature=float(t)))['Q_total_kW'])
        yb.append(calculate(with_parameters(cb,gas_temperature=float(t)))['Q_total_kW'])
    fig,ax=plt.subplots(figsize=(7.1,3.35),dpi=140)
    ax.plot(xx,ya,'o-',label='Вариант A');ax.plot(xx,yb,'s--',label='Вариант B')
    ax.set_xlabel('Температура газов, °C');ax.set_ylabel('Теплопоступления, кВт')
    ax.grid(alpha=.25);ax.legend(loc='best');fig.tight_layout()
    out=BytesIO();fig.savefig(out,format='png',dpi=150,bbox_inches='tight');plt.close(fig);out.seek(0)
    return out

def create_report(ca, cb=None, *, title='Расчет теплопоступлений по модели М1', notes=''):
    ra=calculate(ca)
    if cb is None: cb=ca
    rb=calculate(cb)
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='RusTitle',fontName='DejaVuBold',fontSize=15,leading=20,alignment=TA_CENTER,spaceAfter=12))
    styles.add(ParagraphStyle(name='RusSection',fontName='DejaVuBold',fontSize=10.5,leading=15,spaceBefore=10,spaceAfter=6))
    styles.add(ParagraphStyle(name='RusBody',fontName='DejaVu',fontSize=8.5,leading=13,spaceAfter=5))
    styles.add(ParagraphStyle(name='RusSmall',fontName='DejaVu',fontSize=7.6,leading=11,spaceAfter=5))
    stream=BytesIO()
    doc=SimpleDocTemplate(stream,pagesize=(210*mm,297*mm),rightMargin=18*mm,leftMargin=18*mm,topMargin=15*mm,bottomMargin=15*mm,title='Отчет М1')
    P=lambda s: Paragraph(s,styles['RusBody'])
    story=[Paragraph(title,styles['RusTitle']),P('Модель: стационарные теплопоступления через ограждения и лучистое излучение открытого проёма.'),P('Сценарии A и B. Расчетные результаты приведены ниже; значения условны в пределах допущений М1.')]
    if notes: story.append(P('Примечание: '+notes.replace('&','&amp;').replace('<','&lt;')))
    rows=[['Показатель','Вариант A','Вариант B','B − A']]
    metrics=[('Суммарные теплопоступления, кВт','Q_total_kW'),('Стенки, кВт','Q_walls_kW'),('Свод, кВт','Q_roof_kW'),('Закрытая дверца, кВт','Q_door_kW'),('Открытый проём, кВт','Q_open_kW'),('Конвекция снаружи, кВт','Q_conv_kW'),('Излучение, кВт','Q_rad_kW'),('Температура стенки, °C','T_wall_C'),('Температура свода, °C','T_roof_C'),('Температура дверцы, °C','T_door_C'),('Справочная оценка пода, кВт','Q_floor_aux_kW')]
    for label,key in metrics:
        rows.append([label,f'{ra[key]:.3f}',f'{rb[key]:.3f}',f'{rb[key]-ra[key]:+.3f}'])
    story.append(Paragraph('1. Результаты расчета',styles['RusSection']))
    t=Table(rows,colWidths=[89*mm,27*mm,27*mm,27*mm],repeatRows=1,hAlign='LEFT')
    t.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),'DejaVu'),('FONTSIZE',(0,0),(-1,-1),7),('LEADING',(0,0),(-1,-1),10),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8eff5')),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#cbd5df')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
    story.extend([t,Spacer(1,5*mm),Paragraph('2. График изменения температуры газов',styles['RusSection'])])
    graph=_plot(ca,cb,ra,rb)
    story.append(Image(graph,width=167*mm,height=79*mm))
    story.append(Paragraph('3. Исходные параметры',styles['RusSection']))
    d1=asdict(ca);d2=asdict(cb)
    names={'gas_temperature':'Температура газов, °C','air_temperature':'Температура воздуха, °C','surroundings_temperature':'Температура ограждений, °C','opening_minutes':'Открытие, мин/ч','opening_factor':'Коэффициент диафрагмирования','emissivity':'Степень черноты','length':'Длина, м','width':'Ширина, м','height':'Высота, м','opening_width':'Ширина проёма, м','opening_height':'Высота проёма, м','chamotte':'Толщина шамота, м','trepel':'Толщина трепела, м','trepel_conductivity':'Теплопроводность трепела, Вт/(м·К)','front_capture':'Улавливание конвекции фронта, доля','door_capture':'Улавливание конвекции дверцы, доля','aperture_mode':'Режим излучения проёма'}
    p_rows=[['Параметр','A','B']]
    for key,label in names.items():
        va=d1[key];vb=d2[key]
        if isinstance(va,float):va=f'{va:.4g}'
        if isinstance(vb,float):vb=f'{vb:.4g}'
        p_rows.append([label,str(va),str(vb)])
    ptable=Table(p_rows,colWidths=[113*mm,28*mm,28*mm],repeatRows=1)
    ptable.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),'DejaVu'),('FONTSIZE',(0,0),(-1,-1),7),('LEADING',(0,0),(-1,-1),10),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#cbd5df')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8eff5')),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
    story.append(ptable)
    story.append(Paragraph('4. Формулы, источники и ограничения',styles['RusSection']))
    for line in [
        'A(t) = −4,276914342·10⁻¹⁰·t³ + 9,45021501·10⁻⁷·t² − 0,00102025534·t + 1,684798607 (20–980 °C).',
        'Наружное излучение: q = ε·σ·[(tпов + 273,15)⁴ − (tогр + 273,15)⁴].',
        'Излучение открытого проёма для базового режима gross: Q = φ·5,77·(Tг/100)⁴·F·β; β = τ/60.',
        'φ = 0,70 — приближенная оценка по рис. V.2; при иной геометрии проёма значение требуется определять заново.',
        'Источник: Богословский В. Н., Новожилов В. И., Симаков Б. Д., Титов В. П. Отопление и вентиляция. Ч. II. Вентиляция. М.: Стройиздат, 1976. Табл. V.2, рис. V.2.',
        'В Q помещения НЕ включены газообмен через открытый проём, нагрев основания, аккумуляция теплоты, горение топлива; расчет пода отдельный, стационарный, одномерный.',
        'Невязка баланса означает только сходимость итераций и не подтверждает точность методики экспериментально.'
    ]:story.append(Paragraph(line,styles['RusSmall']))
    doc.build(story)
    return stream.getvalue()
