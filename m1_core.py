"""M1 heat-transfer calculator, based on corrected model and user-supplied method.

This is a steady-state calculation of *selected heat gains* from exposed furnace
surfaces and thermal radiation through the opening, not a full room load.
Original interpretation of the opening uses *gross* emission instead of net
exchange. A net diagnostic is also returned.
"""
from dataclasses import dataclass, replace, asdict
import math
from typing import Dict

SIGMA = 5.670374419e-8
C0 = 5.77  # W/(m2 K4), fourth powers expressed as (K/100)^4

@dataclass(frozen=True)
class Furnace:
    # Outer furnace geometry
    length: float = 2.5
    width: float = 2.0
    height: float = 1.5
    opening_width: float = 0.6
    opening_height: float = 0.5
    frame_margin: float = 0.0
    # Double layer wall/roof
    chamotte: float = 0.232
    trepel: float = 0.232
    trepel_conductivity: float = 0.198
    chamotte_a: float = 0.838
    chamotte_b: float = 0.000582
    # Door
    door_chamotte: float = 0.115
    door_iron: float = 0.015
    iron_conductivity: float = 39.6
    # Thermal boundary conditions
    air_temperature: float = 20.0
    surroundings_temperature: float = 20.0
    gas_temperature: float = 750.0
    inside_wall_delta: float = 5.0
    inside_door_delta: float = 10.0
    emissivity: float = 0.93
    opening_minutes: float = 12.0
    # Approximate reading of Bogoslovsky fig. V.2: 0.695 -> rounded 0.70
    opening_factor: float = 0.70
    # Experimental local extraction fractions, OFF by default
    front_capture: float = 0.0
    door_capture: float = 0.0
    # Floor: explicitly labeled simple 1D auxiliary estimate
    floor_area: float = 1.685184
    floor_ash_thickness: float = 0.0
    floor_ash_conductivity: float = 0.20
    concrete_thickness: float = 1.0
    concrete_conductivity: float = 1.74
    floor_bottom_temperature: float = 20.0
    # `gross`: M1 original aperture blackbody emission, `net`: net to surroundings
    aperture_mode: str = 'gross'


def cubic_A(ts: float) -> float:
    """Least-squares cubic for Bogoslovsky table V.2 (20–980°C only)."""
    return (-4.276914342e-10 * ts**3 + 9.45021501e-7 * ts**2
            - 0.00102025534 * ts + 1.684798607)


def validate(c: Furnace) -> None:
    for key in ('length','width','height','opening_width','opening_height',
                'chamotte','trepel','trepel_conductivity','door_chamotte',
                'door_iron','iron_conductivity','concrete_thickness',
                'concrete_conductivity','floor_ash_conductivity'):
        if getattr(c, key) <= 0:
            raise ValueError(f'{key}: требуется положительное значение')
    if not (c.opening_width < c.width and c.opening_height < c.height):
        raise ValueError('Проём должен помещаться во фронтальной стене')
    if 2*(c.chamotte+c.trepel) >= min(c.length,c.width):
        raise ValueError('Слишком толстая кладка для наружной геометрии')
    if not 0 <= c.opening_minutes <= 60:
        raise ValueError('Продолжительность открытия: от 0 до 60 мин/ч')
    for key in ('emissivity','opening_factor','front_capture','door_capture'):
        if not 0 <= getattr(c,key) <= 1:
            raise ValueError(f'{key} должен быть от 0 до 1')
    if c.frame_margin < 0 or c.floor_area <= 0 or c.floor_ash_thickness < 0:
        raise ValueError('Некорректная геометрия дверцы или пода')
    if c.aperture_mode not in ('gross','net'):
        raise ValueError('aperture_mode: gross или net')
    for k in ('air_temperature','surroundings_temperature','floor_bottom_temperature'):
        if getattr(c,k) < -273.15:
            raise ValueError('Недопустимая температура ниже абсолютного нуля')
    if c.gas_temperature - max(c.inside_wall_delta,c.inside_door_delta) <= max(c.air_temperature,c.surroundings_temperature):
        raise ValueError('Температура внутренней поверхности не выше температуры помещения')


def external(ts: float, c:Furnace, kind:str) -> Dict[str,float]:
    # Original M1 uses surface/surrounding temperature rise in alpha convection.
    a = cubic_A(ts)
    if not 20 <= ts <= 980:
        raise ValueError('Температура поверхности вышла за диапазон A(t): 20...980 °C')
    multiplier = 1.3 if kind=='roof' else 1.0
    h = multiplier*a*max(ts-c.surroundings_temperature,0.0)**(1.0/3.0)
    qconv = h*(ts-c.air_temperature)
    qrad = c.emissivity*SIGMA*((ts+273.15)**4-(c.surroundings_temperature+273.15)**4)
    hrad=(qrad/(ts-c.surroundings_temperature)) if abs(ts-c.surroundings_temperature)>1e-8 else 4*c.emissivity*SIGMA*(ts+273.15)**3
    return {'h_conv':h,'h_rad':hrad,'q_conv':qconv,'q_rad':qrad,'A':a}


def integral_chamotte(hi:float,lo:float,c:Furnace)->float:
    return c.chamotte_a*(hi-lo)+0.5*c.chamotte_b*(hi**2-lo**2)


def conductive(ts:float,hot:float,c:Furnace,kind:str):
    if kind=='door':
        r2=c.door_iron/c.iron_conductivity
        first=c.door_chamotte
    else:
        r2=c.trepel/c.trepel_conductivity
        first=c.chamotte
    lo=0.0
    hi=(hot-ts)/r2
    for _ in range(65):
        q=(lo+hi)/2
        tj=ts+q*r2
        balance=integral_chamotte(hot,tj,c)/first-q
        if balance>0:lo=q
        else:hi=q
    q=(lo+hi)/2
    return q,ts+q*r2


def solve_surface(c:Furnace,kind:str):
    hot=c.gas_temperature-(c.inside_door_delta if kind=='door' else c.inside_wall_delta)
    lo=max(c.air_temperature,c.surroundings_temperature,20.0)
    if hot<=lo: raise ValueError('Внутренняя температура меньше допустимой наружной')
    hi=hot
    for _ in range(75):
        mid=(lo+hi)/2
        q,tj=conductive(mid,hot,c,kind)
        qout=external(mid,c,kind)
        if q>qout['q_conv']+qout['q_rad']:
            lo=mid
        else:
            hi=mid
    ts=(lo+hi)/2
    q,tj=conductive(ts,hot,c,kind)
    ext=external(ts,c,kind)
    return {'temperature':ts,'interface_temperature':tj,'inner_temperature':hot,
            'q_cond':q,**ext,'balance_error_pct':100*abs(q-ext['q_conv']-ext['q_rad'])/max(q,1e-12)}


def floor_estimate(c:Furnace)->float:
    """Stationary 1D proxy through inner footprint only: not ground loss.

    This is not the Bogoslovsky 3D spreading resistance nor the transient model.
    An ash layer can be included for illustrative comparison.
    """
    hot=c.gas_temperature-c.inside_wall_delta
    cold=c.floor_bottom_temperature
    if hot<=cold: return 0
    ts=hot
    # Chamotte conductivity evaluated at mean of nominal hot/cold as 1D approximation.
    lam=c.chamotte_a+c.chamotte_b*((hot+cold)/2)
    R=(c.chamotte/lam + c.trepel/c.trepel_conductivity
       + c.concrete_thickness/c.concrete_conductivity
       + c.floor_ash_thickness/c.floor_ash_conductivity)
    return c.floor_area*(hot-cold)/R


def calculate(c:Furnace):
    validate(c)
    wall=solve_surface(c,'wall')
    roof=solve_surface(c,'roof')
    door=solve_surface(c,'door')
    area_op=c.opening_width*c.opening_height
    a_front=(c.width*c.height-area_op)
    area_door=(c.opening_width+2*c.frame_margin)*(c.opening_height+2*c.frame_margin)
    area_front=a_front-(area_door-area_op)
    if area_front<=0:raise ValueError('Площадь рамы слишком велика')
    area_other=(c.width+2*c.length)*c.height
    area_walls=area_other+area_front
    area_roof=c.length*c.width
    beta=c.opening_minutes/60.0
    wallrad=area_walls*wall['q_rad'];wallconv=(area_other+area_front*(1-c.front_capture))*wall['q_conv']
    roofrad=area_roof*roof['q_rad'];roofconv=area_roof*roof['q_conv']
    doorrad=(1-beta)*area_door*door['q_rad']
    doorconv=(1-beta)*area_door*(1-c.door_capture)*door['q_conv']
    TgK=c.gas_temperature+273.15
    if c.aperture_mode=='gross':
        qo=c.opening_factor*C0*(TgK/100)**4*area_op*beta
    else:
        qo=c.opening_factor*SIGMA*(TgK**4-(c.surroundings_temperature+273.15)**4)*area_op*beta
    qsum=wallrad+wallconv+roofrad+roofconv+doorrad+doorconv+qo
    return {'Q_total_kW':qsum/1000,'Q_walls_kW':(wallrad+wallconv)/1000,
            'Q_roof_kW':(roofrad+roofconv)/1000,'Q_door_kW':(doorrad+doorconv)/1000,
            'Q_open_kW':qo/1000,
            'Q_conv_kW':(wallconv+roofconv+doorconv)/1000,
            'Q_rad_kW':(wallrad+roofrad+doorrad+qo)/1000,
            'Q_floor_aux_kW':floor_estimate(c)/1000,
            'T_wall_C':wall['temperature'],'T_roof_C':roof['temperature'],
            'T_door_C':door['temperature'],
            'h_wall':wall['h_conv'],'h_roof':roof['h_conv'],'h_door':door['h_conv'],
            'max_balance_pct':max(wall['balance_error_pct'],roof['balance_error_pct'],door['balance_error_pct']),
            'F_wall_m2':area_walls,'F_roof_m2':area_roof,'F_door_m2':area_door,
            'F_open_m2':area_op,'F_floor_m2':c.floor_area,'beta':beta}


def with_parameters(c:Furnace,**values)->Furnace:
    return replace(c,**values)
