"""Interactive Russian-language Streamlit application for corrected M1 furnace model."""
from dataclasses import asdict
import io
import json
from typing import Dict

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from m1_core import Furnace, calculate, with_parameters, cubic_A
from report_pdf import create_report

st.set_page_config(page_title='М1 | Теплопоступления кирпичной топки',
                   page_icon='🔥', layout='wide')

COLORS=['#e67e22','#2878b5','#64a74c','#bf4c71','#7b61a8']

@st.cache_data(show_spinner=False)
def do_calculation(params:dict)->dict:
    return calculate(Furnace(**params))

@st.cache_data(show_spinner=False)
def sweep(params:dict,field:str, values:tuple)->pd.DataFrame:
    c=Furnace(**params)
    rows=[]
    for value in values:
        v=calculate(with_parameters(c,**{field:float(value)}))
        rows.append({'x':value,**v})
    return pd.DataFrame(rows)

@st.cache_data(show_spinner=False)
def map_values(params:dict,xfield:str,xvalues:tuple,yfield:str,yvalues:tuple, key:str)->np.ndarray:
    c=Furnace(**params)
    z=np.zeros((len(yvalues),len(xvalues)),float)
    for j,y in enumerate(yvalues):
        for i,x in enumerate(xvalues):
            v=calculate(with_parameters(c,**{xfield:float(x),yfield:float(y)}))
            z[j,i]=v[key]
    return z

def chart_layout(fig,title,xlabel,ylabel=None):
    fig.update_layout(title=title, template='plotly_white',
                      margin=dict(l=20,r=20,t=65,b=35),legend=dict(orientation='h',y=-0.2),
                      xaxis_title=xlabel,yaxis_title=ylabel,height=450)
    return fig

st.title('М1 · Теплопоступления от кирпичной топки')
st.caption('Веб-калькулятор по исправленной методике на основе Богословского: конвекция, излучение, многослойная кладка, периодическое открытие дверцы.')

with st.sidebar:
    st.header('Исходные параметры')
    with st.expander('Температуры и режим работы',expanded=True):
        t_g=st.number_input('Температура газов, °C',min_value=120.0,max_value=1100.0,value=750.0,step=10.0)
        t_air=st.number_input('Температура воздуха помещения, °C',min_value=20.0,max_value=45.0,value=20.0,step=1.0,
                              help='Коэффициент A(t) применяется при температуре наружных поверхностей не ниже 20 °C.')
        t_surr=st.number_input('Температура окружающих поверхностей, °C',min_value=20.0,max_value=50.0,value=20.0,step=1.0)
        duration=st.slider('Открытие дверцы, мин/ч',0.0,30.0,12.0,0.5)
        factor=st.slider('Коэффициент диафрагмирования φ',0.30,1.00,0.70,0.005,
                         help='0,70 — приближенное считывание с рис. V.2 Богословского для отверстия 600×500 мм и толщины канала 464 мм; не универсальная константа.')
        emiss=st.slider('Степень черноты наружной кладки ε',0.50,1.00,0.93,0.01)
        aperture_mode=st.radio('Излучение открытого проёма',options=['gross','net'],
                               format_func=lambda x:'М1: полное излучение полости' if x=='gross' else 'Нетто-обмен (диагностический вариант)',
                               help='В основной М1 излучение проёма считается без вычитания встречного излучения помещения.')

    with st.expander('Геометрия',expanded=False):
        L=st.number_input('Наружная длина топки, м',min_value=1.0,max_value=8.0,value=2.5,step=0.1)
        W=st.number_input('Наружная ширина, м',min_value=1.0,max_value=8.0,value=2.0,step=0.1)
        H=st.number_input('Высота топки, м',min_value=0.7,max_value=5.0,value=1.5,step=0.1)
        opw=st.number_input('Ширина проёма, м',min_value=0.1,max_value=1.8,value=0.6,step=0.05)
        oph=st.number_input('Высота проёма, м',min_value=0.1,max_value=1.2,value=0.5,step=0.05)
        margin=st.number_input('Дополнительная ширина обрамления дверцы, м',min_value=0.0,max_value=0.2,value=0.0,step=0.01)
        st.caption('При изменении геометрии проёма значение φ нужно проверить заново по графику; автоматически оно не пересчитывается.')

    with st.expander('Ограждения и теплофизические свойства',expanded=False):
        cham=st.number_input('Толщина шамотного слоя, мм',min_value=50,max_value=400,value=232,step=5)
        trep=st.number_input('Толщина трепельного слоя, мм',min_value=50,max_value=500,value=232,step=5)
        lambda_t=st.number_input('Теплопроводность трепельного кирпича, Вт/(м·К)',min_value=0.05,max_value=0.8,value=0.198,step=0.01,format='%.3f')
        dfire=st.number_input('Шамот в дверце, мм',min_value=10,max_value=350,value=115,step=5)
        dcast=st.number_input('Чугун в дверце, мм',min_value=2,max_value=40,value=15,step=1)
        wall_offset=st.number_input('Перепад от газов до внутренней поверхности кладки, К',min_value=0,max_value=80,value=5)
        door_offset=st.number_input('Перепад от газов до внутренней поверхности дверцы, К',min_value=0,max_value=80,value=10)
        st.caption('Теплопроводность шамота: λ=0,838+0,000582·t (Вт/(м·К)).')

    with st.expander('Сплошной под — только справочная стационарная оценка',expanded=False):
        auto_area=st.checkbox('Определять площадь пода по внутренним размерам',value=True)
        if auto_area:
            area_floor=max(0.0,(L-2*(cham+trep)/1000)*(W-2*(cham+trep)/1000))
            st.write(f'Внутренняя площадь пода: **{area_floor:.3f} м²**')
        else:
            area_floor=st.number_input('Внутренняя площадь пода, м²',min_value=0.1,max_value=20.0,value=1.685,step=0.05)
        ash_mm=st.number_input('Толщина золы, мм',min_value=0,max_value=100,value=0,step=5)
        ash_lam=st.number_input('λ золы, Вт/(м·К)',min_value=0.05,max_value=1.00,value=0.20,step=0.05)
        bet_thickness=st.number_input('Толщина бетона, м',min_value=0.1,max_value=2.0,value=1.0,step=0.1)
        bet_lam=st.number_input('λ бетона, Вт/(м·К)',min_value=0.3,max_value=3.0,value=1.74,step=0.05)
        t_bottom=st.number_input('Температура нижней границы, °C',min_value=-10.0,max_value=100.0,value=20.0,step=5.0)
        st.warning('Под не включен в Q помещения. Оценка 1D без теплоемкости и прогрева основания; не заменяет нестационарную модель второй статьи.')

    with st.expander('Локальное улавливание — только сценарий',expanded=False):
        hood_front=st.slider('Улавливание конвекции фронтальной стенки, %',0,100,0)
        hood_door=st.slider('Улавливание конвекции дверцы, %',0,100,0)

c=Furnace(
    length=L,width=W,height=H,opening_width=opw,opening_height=oph,frame_margin=margin,
    chamotte=cham/1000,trepel=trep/1000,trepel_conductivity=lambda_t,
    door_chamotte=dfire/1000,door_iron=dcast/1000,
    gas_temperature=t_g,air_temperature=t_air,surroundings_temperature=t_surr,
    opening_minutes=duration,opening_factor=factor,emissivity=emiss,
    inside_wall_delta=wall_offset,inside_door_delta=door_offset,
    front_capture=hood_front/100,door_capture=hood_door/100,
    floor_area=area_floor, floor_ash_thickness=ash_mm/1000,floor_ash_conductivity=ash_lam,
    concrete_thickness=bet_thickness,concrete_conductivity=bet_lam,floor_bottom_temperature=t_bottom,
    aperture_mode=aperture_mode,
)
params=asdict(c)
try:
    r=do_calculation(params)
except Exception as exc:
    st.error(f'Расчет не выполнен: {exc}')
    st.stop()

if (opw,oph,cham,trep)!=(0.6,0.5,232,232):
    st.warning('Геометрия изменена: коэффициент φ = %.3f теперь является самостоятельным сценарием и требует пересчета по графику для новых размеров.'%factor)

m1,m2,m3,m4=st.columns(4)
m1.metric('Учитываемые теплопоступления',f"{r['Q_total_kW']:.3f} кВт")
m2.metric('Конвекция снаружи',f"{r['Q_conv_kW']:.3f} кВт")
m3.metric('Излучение (включая проём)',f"{r['Q_rad_kW']:.3f} кВт")
m4.metric('Макс. невязка',f"{r['max_balance_pct']:.2e} %")

st.info('Q помещения включает стенки, свод, закрытую дверцу и излучение открытого проёма. НЕ включает конвективный обмен газами через открытый проём, пол, основание, вытяжной зонт и теплоту, накопленную в кладке.')

basic,curves,maps,quality,methods,compare,report=st.tabs(['Результаты','Зависимости','Режимные карты','Проверки и экспорт','Методика и литература','Сравнение вариантов','PDF-отчёт'])

with basic:
    ca,cb=st.columns([1.2,1.0])
    with ca:
        labels=['Вертикальные стенки','Свод','Закрытая дверца','Открытый проём']
        vals=[r['Q_walls_kW'],r['Q_roof_kW'],r['Q_door_kW'],r['Q_open_kW']]
        f=go.Figure(go.Bar(x=labels,y=vals,marker_color=COLORS[:4],text=[f'{v:.2f}' for v in vals],textposition='outside'))
        st.plotly_chart(chart_layout(f,'Состав теплопоступлений','Элемент','кВт'),use_container_width=True)
    with cb:
        labels=['Стенки','Свод','Дверца']
        temps=[r['T_wall_C'],r['T_roof_C'],r['T_door_C']]
        f=go.Figure(go.Bar(x=labels,y=temps,marker_color=COLORS[:3],text=[f'{v:.1f}' for v in temps],textposition='outside'))
        st.plotly_chart(chart_layout(f,'Температуры наружных поверхностей','Элемент','°C'),use_container_width=True)
    st.write('**Вспомогательный поток через сплошной под (1D):** %.3f кВт — не суммируется с теплопоступлениями в помещение.'%r['Q_floor_aux_kW'])
    st.dataframe(pd.DataFrame([{'Показатель':k,'Значение':round(v,5)} for k,v in r.items()]),use_container_width=True,hide_index=True)

with curves:
    minT=max(150.0,t_air+max(wall_offset,door_offset)+30)
    temp_hi=min(1050.0,max(t_g+100,850))
    temp_lo=max(minT,min(t_g-100,650))
    tt=np.linspace(temp_lo,temp_hi,41)
    data=sweep(params,'gas_temperature',tuple(np.round(tt,4)))
    f=go.Figure()
    for col,name,color in [('Q_total_kW','Итого',COLORS[0]),('Q_walls_kW','Стенки',COLORS[1]),('Q_roof_kW','Свод',COLORS[2]),('Q_door_kW','Дверца',COLORS[3]),('Q_open_kW','Проём',COLORS[4])]:
        f.add_trace(go.Scatter(x=tt,y=data[col],name=name,line=dict(color=color,width=3 if col=='Q_total_kW' else 2)))
    st.plotly_chart(chart_layout(f,'Влияние температуры газов','Температура газов, °C','Теплопоступления, кВт'),use_container_width=True)
    ca,cb=st.columns(2)
    with ca:
        dd=np.arange(0,30.01,1)
        d=sweep(params,'opening_minutes',tuple(dd))
        f=go.Figure(go.Scatter(x=dd,y=d['Q_total_kW'],mode='lines',line=dict(color=COLORS[0],width=3)))
        st.plotly_chart(chart_layout(f,'Влияние времени открытия','Мин/ч','кВт'),use_container_width=True)
    with cb:
        # geometrically permitted lower/upper insulation for all values
        max_trep=(min(L,W)/2 - c.chamotte - .02)*1000
        bounds=[max(50.0,trep-110),min(500.0,max_trep,trep+110)]
        if bounds[1]>bounds[0]:
            vv=np.linspace(*bounds,30)
            ins=sweep(params,'trepel',tuple(np.round(vv/1000,6)))
            f=go.Figure(go.Scatter(x=vv,y=ins['Q_total_kW'],mode='lines',line=dict(color=COLORS[1],width=3)))
            st.plotly_chart(chart_layout(f,'Влияние изоляции','Толщина трепельного слоя, мм','кВт'),use_container_width=True)

with maps:
    st.caption('Карта 1: температура газов × время открытия. Карта 2: температура газов × толщина трепельного слоя. Узлы сетки вычислены по исправленной М1; линии изолиний интерполируются графическим движком между узлами.')
    resolution=st.select_slider('Разрешение режимной карты',options=[13,21,31],value=21,format_func=lambda x:f'{x} × {x}')
    marginT=max(25.0,min(100.0,t_g-120))
    xs=np.linspace(max(t_g-marginT,120,t_air+door_offset+10),min(t_g+marginT,1050),resolution)
    ys=np.linspace(0, min(30, max(20,duration+8)),resolution)
    with st.spinner('Расчет режимных карт...'):
        Z=map_values(params,'gas_temperature',tuple(np.round(xs,4)), 'opening_minutes',tuple(np.round(ys,4)),'Q_total_kW')
    f=go.Figure(go.Contour(x=xs,y=ys,z=Z,colorscale='Turbo',colorbar=dict(title='кВт'),contours=dict(showlabels=True),line=dict(width=.3)))
    f.add_trace(go.Scatter(x=[t_g],y=[duration],mode='markers',marker=dict(color='white',size=11,line=dict(color='black',width=2)),name='Выбранный режим'))
    st.plotly_chart(chart_layout(f,'Карта 1 — температура газов × время открытия','Температура газов, °C','Открытие, мин/ч'),use_container_width=True)
    max_trep=(min(L,W)/2-c.chamotte-.02)*1000
    y0=max(50.0,trep-110);y1=min(500.0,max_trep,trep+110)
    if y1>y0:
        yins=np.linspace(y0,y1,resolution)
        with st.spinner('Расчет карты теплоизоляции...'):
            ZZ=map_values(params,'gas_temperature',tuple(np.round(xs,4)),'trepel',tuple(np.round(yins/1000,6)),'Q_total_kW')
        f=go.Figure(go.Contour(x=xs,y=yins,z=ZZ,colorscale='Viridis',colorbar=dict(title='кВт'),contours=dict(showlabels=True)))
        f.add_trace(go.Scatter(x=[t_g],y=[trep],mode='markers',marker=dict(color='red',size=10,line=dict(color='white',width=2)),name='Выбранный режим'))
        st.plotly_chart(chart_layout(f,'Карта 2 — температура газов × толщина изоляции','Температура газов, °C','Трепельный слой, мм'),use_container_width=True)
        # Comparison of equivalent measures
        base=r['Q_total_kW']
        scenario_short=calculate(with_parameters(c,opening_minutes=max(0,duration-6)))['Q_total_kW']
        data=pd.DataFrame({'Сценарий':['Выбранный режим','Дверца: −6 мин/ч','Изоляция: +40 мм'],
                           'Q, кВт':[base,scenario_short,calculate(with_parameters(c,trepel=min(y1/1000,trep/1000+.04)))['Q_total_kW']]})
        f=go.Figure(go.Bar(x=data['Сценарий'],y=data['Q, кВт'],marker_color=COLORS[:3]))
        st.plotly_chart(chart_layout(f,'Сравнение мероприятий (сценарное)','Мероприятие','кВт'),use_container_width=True)
        st.download_button('Скачать карту 1 (CSV)',pd.DataFrame(Z,index=np.round(ys,2),columns=np.round(xs,2)).to_csv(sep=';',decimal=',').encode('utf-8-sig'),'M1_map_temperature_door.csv','text/csv')
        st.download_button('Скачать карту 2 (CSV)',pd.DataFrame(ZZ,index=np.round(yins,2),columns=np.round(xs,2)).to_csv(sep=';',decimal=',').encode('utf-8-sig'),'M1_map_temperature_insulation.csv','text/csv')

with quality:
    st.subheader('Контроль расчета')
    st.success('Численная невязка баланса стенок, свода и дверцы: %.3e %%.'%r['max_balance_pct'])
    st.markdown('**Источник:** Богословский В. Н. и др. *Отопление и вентиляция. Ч. II. Вентиляция*. Стройиздат, 1976. Таблица V.2 и рисунок V.2.')
    st.latex(r'A(t)=-4.276914342\cdot10^{-10}t^3+9.45021501\cdot10^{-7}t^2-0.00102025534t+1.684798607')
    st.latex(r'q_{\mathrm{изл}}=\varepsilon\sigma[(t_{\mathrm{п}}+273.15)^4-(t_{\mathrm{огр}}+273.15)^4]')
    st.warning('A(t) — кубическая аппроксимация только для диапазона температур поверхности 20–980 °C. φ≈0,70 считывается с графика приблизительно; при изменении толщины канала и размеров проёма его надо определить заново. Конвекция через открытый проём, горение топлива и нестационарный нагрев не моделируются.')
    st.caption('Формула конвекции из исходной методики использует t поверхности − t окружающих ограждений для h, а t поверхности − t воздуха для q. Это допущение сохранено и должно быть пересмотрено при значительном различии двух температур.')
    st.download_button('Скачать результаты (CSV)', pd.DataFrame([r]).to_csv(index=False,sep=';',decimal=',').encode('utf-8-sig'),'M1_result.csv','text/csv')
    st.download_button('Скачать текущие параметры (JSON)',json.dumps(params,ensure_ascii=False,indent=2).encode('utf-8'),'M1_parameters.json','application/json')
    st.download_button('Скачать температурную серию (CSV)',data.to_csv(index=False,sep=';',decimal=',').encode('utf-8-sig'),'M1_temperature_series.csv','text/csv')

# Extra research tools: source transparency, A/B comparison and generated PDF.
with methods:
    st.header('Математическая модель М1')
    st.markdown('М1 оценивает **стационарные теплопоступления** от наружных поверхностей топки и излучение через открытый загрузочный проём. Это не модель полной тепловой мощности печи.')
    st.subheader('1. Теплопроводность двухслойной кладки')
    st.latex(r'q=\frac{t_{\rm вн}-t_{\rm сопр}}{\delta_{\rm ш}/\lambda_{\rm ш,ср}}=\frac{t_{\rm сопр}-t_{\rm пов}}{\delta_{\rm т}/\lambda_{\rm т}}')
    st.latex(r'\lambda_{\rm ш}(t)=0.838+0.000582t')
    st.caption('Шамот учитывается интегрированием λ(t) по температуре. Температура на сопряжении слоев определяется из непрерывности теплового потока.')
    st.subheader('2. Конвекция на наружной поверхности')
    st.latex(r'q_{\rm конв}=\alpha_{\rm конв}(t_{\rm пов}-t_{\rm в})')
    st.latex(r'\alpha_{\rm конв}=kA(t_{\rm пов})(t_{\rm пов}-t_{\rm огр})^{1/3},\qquad k=1\;\mathrm{(стенки,\ дверца)},\;k=1.3\;\mathrm{(свод)}')
    st.latex(r'A(t)=-4.276914342\cdot10^{-10}t^3+9.45021501\cdot10^{-7}t^2-0.00102025534t+1.684798607')
    st.caption('Кубический полином — аппроксимация табл. V.2 первоисточника, а не оригинальная формула автора. Область применения: наружная поверхность 20–980 °C.')
    st.subheader('3. Излучение с наружных поверхностей')
    st.latex(r'q_{\rm изл}=\varepsilon\sigma\left[(t_{\rm пов}+273.15)^4-(t_{\rm огр}+273.15)^4\right]')
    st.subheader('4. Открытый загрузочный проём')
    st.latex(r'Q_{\rm отв}=\varphi_{\rm отв}\,C_0\left(\frac{T_{\rm г}}{100}\right)^4F_{\rm отв}\,\frac{\tau}{60}')
    st.caption('Это основной (gross) вариант М1. В диагностическом режиме net используется разность четвертых степеней температур. Значение φ≈0,70 ориентировочно принято по рис. V.2 для базовой геометрии; автоматической интерполяции графика в программе нет.')
    st.subheader('5. Учет времени работы дверцы')
    st.latex(r'Q_{\rm двери}=\left(q_{\rm конв,двери}+q_{\rm изл,двери}\right)F_{\rm двери}\left(1-\frac{\tau}{60}\right)')
    st.markdown('**Источник:** Богословский В. Н., Новожилов В. И., Симаков Б. Д., Титов В. П. *Отопление и вентиляция. Ч. II. Вентиляция*. М.: Стройиздат, 1976, табл. V.2, рис. V.2, пример V.1.')
    st.link_button('Открыть оцифрованный учебник', 'https://djvu.online/file/tS1AjcDNnrgMU')
    st.warning('Ограничения: не моделируются конвекция горячих газов через проём, неоднородная температура внутренней поверхности, горение, тепловая инерция и нагрев основания. Коэффициенты материалов и облученности должны быть уточнены для реальной печи.')

with compare:
    st.header('Сравнение двух вариантов конструкции или режима')
    st.write('Вариант **A** соответствует текущим параметрам боковой панели. Вариант **B** отличается выбранными характеристиками. Оба варианта рассчитываются одним и тем же модулем М1.')
    scenarios={
      'Изменить время открытия дверцы':('opening_minutes','мин/ч',0.0,30.0,1.0),
      'Изменить температуру газов':('gas_temperature','°C',120.0,1050.0,10.0),
      'Изменить толщину теплоизоляции':('trepel','мм',50.0,500.0,10.0),
      'Изменить коэффициент φ':('opening_factor','—',0.3,1.0,0.01),
      'Изменить ширину проёма':('opening_width','м',0.1,1.8,0.05),
      'Изменить высоту проёма':('opening_height','м',0.1,1.2,0.05),
      'Изменить теплопроводность трепела':('trepel_conductivity','Вт/(м·К)',0.05,0.8,0.01),
    }
    selection=st.selectbox('Изменяемый параметр варианта B',list(scenarios))
    field,unit,low,high,step=scenarios[selection]
    original=getattr(c,field)
    display_orig=original*1000 if field=='trepel' else original
    default_value=float(np.clip(display_orig,low,high))
    valueB=st.number_input('Значение B, '+unit,min_value=float(low),max_value=float(high),value=default_value,step=float(step),key=f'compare_value_{field}')
    with st.expander('Еще три изменяемых параметра B',expanded=False):
        bTemp=st.number_input('Температура газов B, °C',min_value=120.0,max_value=1050.0,value=float(t_g),step=10.0)
        bTime=st.number_input('Открытие B, мин/ч',min_value=0.0,max_value=30.0,value=float(duration),step=1.0)
        bPhi=st.number_input('Коэффициент φ варианта B',min_value=0.3,max_value=1.0,value=float(factor),step=0.01)
    newvalue=float(valueB)/1000 if field=='trepel' else float(valueB)
    overrides={'gas_temperature':bTemp,'opening_minutes':bTime,'opening_factor':bPhi}
    overrides[field]=newvalue
    cB=with_parameters(c,**overrides)
    try:
        rB=calculate(cB)
    except ValueError as exc:
        st.error(f'Для варианта B расчет невозможен: {exc}')
        st.stop()
    st.session_state['m1_variant_b']=asdict(cB)
    st.session_state['m1_variant_b_result']=rB
    if (cB.opening_width,cB.opening_height,cB.chamotte,cB.trepel)!=(c.opening_width,c.opening_height,c.chamotte,c.trepel):
        st.warning('Изменилась геометрия: коэффициент диафрагмирования варианта B нужно обосновать заново по графику Богословского.')
    c1,c2,c3=st.columns(3)
    c1.metric('Вариант A',f"{r['Q_total_kW']:.3f} кВт")
    c2.metric('Вариант B',f"{rB['Q_total_kW']:.3f} кВт")
    c3.metric('Разность B − A',f"{rB['Q_total_kW']-r['Q_total_kW']:+.3f} кВт",f"{(rB['Q_total_kW']/r['Q_total_kW']-1)*100:+.2f}%",delta_color='inverse')
    keys=['Q_walls_kW','Q_roof_kW','Q_door_kW','Q_open_kW']
    labels=['Стенки','Свод','Дверца','Проём']
    fig=go.Figure()
    fig.add_trace(go.Bar(name='A',x=labels,y=[r[k] for k in keys]))
    fig.add_trace(go.Bar(name='B',x=labels,y=[rB[k] for k in keys]))
    fig.update_layout(barmode='group')
    st.plotly_chart(chart_layout(fig,'Структура теплопоступлений: A / B','Элемент','кВт'),use_container_width=True)
    sample=np.linspace(max(120.,min(c.gas_temperature,cB.gas_temperature)-80),min(1050.,max(c.gas_temperature,cB.gas_temperature)+80),25)
    lineA=sweep(asdict(c),'gas_temperature',tuple(np.round(sample,3)))
    lineB=sweep(asdict(cB),'gas_temperature',tuple(np.round(sample,3)))
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=sample,y=lineA['Q_total_kW'],name='A',mode='lines'))
    fig.add_trace(go.Scatter(x=sample,y=lineB['Q_total_kW'],name='B',mode='lines'))
    st.plotly_chart(chart_layout(fig,'Зависимость от температуры газов — два варианта','Температура газов, °C','кВт'),use_container_width=True)
    comparison=pd.DataFrame({'Составляющая':labels+['Итого'], 'A, кВт':[r[k] for k in keys]+[r['Q_total_kW']], 'B, кВт':[rB[k] for k in keys]+[rB['Q_total_kW']]})
    comparison['Разность, кВт']=comparison['B, кВт']-comparison['A, кВт']
    st.dataframe(comparison,use_container_width=True,hide_index=True)
    st.download_button('Скачать сравнение (CSV)',comparison.to_csv(index=False,sep=';',decimal=',').encode('utf-8-sig'),'M1_comparison_AB.csv','text/csv')

with report:
    st.header('Автоматический научно-технический отчет PDF')
    st.write('В отчет входят исходные параметры, результаты A/B, график зависимости от температуры газов, методические формулы, источник и границы применимости.')
    report_name=st.text_input('Заголовок отчета','Расчет теплопоступлений от кирпичной топки по методике М1')
    note=st.text_area('Комментарий к расчету (необязательно)','')
    compare_pdf=st.checkbox('Включить вариант B из вкладки «Сравнение вариантов»',value=True)
    if compare_pdf:
        if 'm1_variant_b' in st.session_state:
            c_report_b=Furnace(**st.session_state['m1_variant_b'])
            st.caption('Для варианта B используются настройки из вкладки «Сравнение вариантов».')
        else:
            c_report_b=c
            st.info('Вариант B пока не настроен: в отчет войдут два одинаковых варианта. Сначала откройте вкладку сравнения.')
    else:
        c_report_b=c
    if st.button('Подготовить PDF-отчет',type='primary'):
        try:
            report_bytes=create_report(c,c_report_b,title=report_name,notes=note)
            st.session_state['m1_pdf_bytes']=report_bytes
            st.success('Отчет сформирован. Скачайте PDF ниже.')
        except Exception as exc:
            st.error(f'Не удалось сформировать PDF: {exc}')
    if 'm1_pdf_bytes' in st.session_state:
        st.download_button('Скачать PDF',st.session_state['m1_pdf_bytes'],file_name='M1_technical_report.pdf',mime='application/pdf')
    st.caption('Для воспроизводимости PDF формируется при нажатии кнопки. Если изменить параметры после генерации, создайте отчет заново.')
