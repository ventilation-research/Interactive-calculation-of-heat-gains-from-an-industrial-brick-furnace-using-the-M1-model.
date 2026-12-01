from dataclasses import replace
import pytest
from m1_core import Furnace, calculate, cubic_A

def test_baseline():
    r=calculate(Furnace())
    assert r['Q_total_kW']==pytest.approx(13.0154052328,rel=1e-8)
    assert r['Q_open_kW']==pytest.approx(2.6557203282,rel=1e-8)
    assert r['T_door_C']==pytest.approx(232.063618,abs=0.001)
    assert r['max_balance_pct']<1e-7

def test_corrected_A():
    assert 1.18 < cubic_A(980) < 1.20
    assert 1.40 < cubic_A(380) < 1.42

def test_sensitivity():
    c=Furnace()
    assert calculate(replace(c,gas_temperature=780))['Q_total_kW']>calculate(replace(c,gas_temperature=720))['Q_total_kW']
    assert calculate(replace(c,opening_minutes=20))['Q_total_kW']>calculate(replace(c,opening_minutes=5))['Q_total_kW']
    assert calculate(replace(c,trepel=.348))['Q_total_kW']<calculate(replace(c,trepel=.232))['Q_total_kW']
    assert calculate(replace(c,opening_factor=.575))['Q_total_kW']==pytest.approx(12.5411694599,rel=1e-8)

def test_floor_not_added_to_room_load():
    c=Furnace()
    r=calculate(c)
    r2=calculate(replace(c,floor_ash_thickness=.08))
    assert r2['Q_floor_aux_kW']<r['Q_floor_aux_kW']
    assert r2['Q_total_kW']==r['Q_total_kW']

def test_invalid_geometry():
    with pytest.raises(ValueError):
        calculate(replace(Furnace(),opening_width=2.5))
