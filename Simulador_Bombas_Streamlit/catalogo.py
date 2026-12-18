"""Lectura y validación de las seis tablas CSV. No depende de Streamlit."""
from pathlib import Path
import csv
import hashlib
import math
import numpy as np


BASE = Path(__file__).resolve().parent.parent / 'Base_Datos_CSV'
SCHEMA = {
    'bombas': 'bomba_id nombre fabricante modelo tipo_bomba origen_datos fuente rpm_nominal observaciones',
    'curvas': 'curva_id bomba_id tipo_curva tipo_dato rpm diametro_impulsor_mm fluido_id temperatura_C norma_prueba metodo_origen fuente observaciones sistema_id_preferido eficiencia_origen',
    'puntos_curva': 'curva_id bomba_id punto caudal_m3_h altura_m eficiencia_pct potencia_eje_kW potencia_absorbida_kW NPSHr_m',
    'fluidos': 'fluido_id nombre fase temperatura_C densidad_kg_m3 viscosidad_dinamica_Pa_s fuente observaciones gravedad_especifica',
    'sistemas': 'sistema_id nombre fluido_id desnivel_m presion_succion_kPa_abs presion_descarga_objetivo_kPa_abs configuracion observaciones modelo A_psi B_psi_GPM2',
    'tramos_tuberia': 'tramo_id sistema_id rama_id longitud_m diametro_interno_m rugosidad_absoluta_m material accesorios_K_total observaciones fraccion_diseno presion_base_psi resistencia_psi_GPM2 Cv',
}


class CatalogError(ValueError):
    pass


def fail(row, message):
    raise CatalogError(f"{row['_archivo']} (fila {row['_fila']}): {message}")


def read_table(folder, name):
    path = folder / f'{name}.csv'
    try:
        with path.open(encoding='utf-8-sig', newline='') as file:
            reader = csv.DictReader(file)
            fields = reader.fieldnames or []
            missing = set(SCHEMA[name].split()) - set(fields)
            if missing:
                raise CatalogError(f'{path.name}: faltan columnas: {", ".join(sorted(missing))}. Use la plantilla actualizada.')
            if len(fields) != len(set(fields)):
                raise CatalogError(f'{path.name}: cabeceras duplicadas.')
            rows = []
            for number, row in enumerate(reader, 2):
                if None in row or any(v is None for v in row.values()):
                    raise CatalogError(f'{path.name} (fila {number}): número de columnas incorrecto; revise comas y comillas.')
                row = {k: v.strip() for k, v in row.items()}
                if any(row.values()):
                    rows.append({**row, '_archivo': path.name, '_fila': number})
            return rows
    except (OSError, UnicodeError, csv.Error) as exc:
        raise CatalogError(f'No se pudo leer {path}: {exc}') from exc


def required(row, field):
    if not row[field]:
        fail(row, f'{field} es obligatorio.')
    return row[field]


def number(row, field, *, optional=False, min_value=None, max_value=None, positive=False):
    text = row[field]
    if not text and optional:
        return None
    try:
        value = float(text)
    except ValueError:
        fail(row, f'{field} debe ser numérico (punto decimal).')
    if not math.isfinite(value) or (positive and value <= 0) or (min_value is not None and value < min_value) or (max_value is not None and value > max_value):
        fail(row, f'{field}: valor no válido ({text}).')
    return value


def index(rows, key):
    result = {}
    for row in rows:
        value = required(row, key)
        if value in result:
            fail(row, f'{key} duplicado: {value}.')
        result[value] = row
    return result


def reference(row, field, target, optional=False):
    key = row[field]
    if not key and optional:
        return None
    if key not in target:
        fail(row, f'{field}={key!r} no existe en la tabla relacionada.')
    return key


def load_catalog(folder=BASE):
    folder = Path(folder)
    data = {name: read_table(folder, name) for name in SCHEMA}
    pumps = index(data['bombas'], 'bomba_id')
    curves = index(data['curvas'], 'curva_id')
    fluids = index(data['fluidos'], 'fluido_id')
    systems = index(data['sistemas'], 'sistema_id')
    index(data['tramos_tuberia'], 'tramo_id')

    fluid_map = {}
    for fid, row in fluids.items():
        rho = number(row, 'densidad_kg_m3', optional=True, positive=True)
        mu = number(row, 'viscosidad_dinamica_Pa_s', optional=True, positive=True)
        sg = number(row, 'gravedad_especifica', optional=True, positive=True)
        fluid_map[fid] = dict(name=required(row, 'nombre'), rho=rho, mu=mu,
            T=number(row, 'temperatura_C', optional=True),
            SG=sg if sg is not None else (rho / 1000 if rho is not None else None),
            source=row['fuente'], notes=row['observaciones'])

    grouped_tramos = {sid: [] for sid in systems}
    for row in data['tramos_tuberia']:
        sid = reference(row, 'sistema_id', systems)
        grouped_tramos[sid].append(row)

    system_map = {}
    for sid, row in systems.items():
        fid = reference(row, 'fluido_id', fluids, optional=True)
        model = required(row, 'modelo').lower()
        conf = required(row, 'configuracion').lower()
        rows = grouped_tramos[sid]
        if not rows:
            fail(row, 'se requiere al menos un tramo o ramal en tramos_tuberia.csv.')
        record = dict(name=required(row, 'nombre'), model=model, fluid_id=fid, notes=row['observaciones'])
        if model == 'darcy':
            if conf != 'serie' or len({r['rama_id'] for r in rows}) != 1:
                fail(row, 'Darcy admite únicamente tramos en serie (un mismo rama_id).')
            dz = number(row, 'desnivel_m')
            p1 = number(row, 'presion_succion_kPa_abs', optional=True, min_value=0)
            p2 = number(row, 'presion_descarga_objetivo_kPa_abs', optional=True, min_value=0)
            if (p1 is None) != (p2 is None):
                fail(row, 'ingrese ambas presiones absolutas o deje ambas vacías (Δp=0).')
            segments = []
            for r in rows:
                segments.append({'Tramo': r['tramo_id'],
                    'L (m)': number(r, 'longitud_m', positive=True),
                    'D (m)': number(r, 'diametro_interno_m', positive=True),
                    'ε (m)': number(r, 'rugosidad_absoluta_m', min_value=0),
                    'K': number(r, 'accesorios_K_total', min_value=0)})
            record.update(dz=dz, p1=p1, p2=p2, segments=segments)
        elif model == 'carranza':
            if conf != 'paralelo_carranza':
                fail(row, 'el modelo carranza requiere configuracion=paralelo_carranza.')
            branches = []
            for r in rows:
                branches.append({'Ramal': required(r, 'rama_id'),
                    'Fracción': number(r, 'fraccion_diseno', positive=True),
                    'C (psi)': number(r, 'presion_base_psi'),
                    'R (psi/GPM²)': number(r, 'resistencia_psi_GPM2', min_value=0),
                    'Cv': number(r, 'Cv', positive=True)})
            if not math.isclose(sum(b['Fracción'] for b in branches), 1, abs_tol=.03):
                fail(row, 'las fracciones de diseño deben sumar aproximadamente 1.')
            record.update(A=number(row, 'A_psi'), B=number(row, 'B_psi_GPM2', min_value=0), branches=branches)
        else:
            fail(row, 'modelo no admitido: utilice darcy o carranza.')
        system_map[sid] = record

    grouped_points = {cid: [] for cid in curves}
    seen = set()
    for row in data['puntos_curva']:
        cid = reference(row, 'curva_id', curves)
        bid = reference(row, 'bomba_id', pumps)
        if curves[cid]['bomba_id'] != bid:
            fail(row, 'bomba_id no coincide con la bomba de curva_id.')
        pid = number(row, 'punto', positive=True)
        if not pid.is_integer():
            fail(row, 'punto debe ser un entero positivo.')
        if (cid, pid) in seen:
            fail(row, f'número de punto duplicado en {cid}.')
        seen.add((cid, pid))
        q = number(row, 'caudal_m3_h', min_value=0)
        h = number(row, 'altura_m', min_value=0)
        e = number(row, 'eficiencia_pct', optional=True, min_value=0, max_value=100)
        for field in ('potencia_eje_kW','potencia_absorbida_kW','NPSHr_m'):
            number(row, field, optional=True, min_value=0)
        grouped_points[cid].append((q, h, np.nan if e is None else e))

    curve_map = {}
    pump_map = {}
    warnings = []
    for bid, row in pumps.items():
        pump_map[bid] = dict(name=required(row, 'nombre'), model=row['modelo'], manufacturer=row['fabricante'],
                             source=row['fuente'], notes=row['observaciones'])
        number(row, 'rpm_nominal', optional=True, positive=True)
    for cid, row in curves.items():
        bid = reference(row, 'bomba_id', pumps)
        fid = reference(row, 'fluido_id', fluids, optional=True)
        sid = reference(row, 'sistema_id_preferido', systems, optional=True)
        if required(row, 'tipo_curva').upper() != 'QH':
            fail(row, 'el simulador requiere curvas tipo QH.')
        rpm = number(row, 'rpm', positive=True)
        diameter = number(row, 'diametro_impulsor_mm', optional=True, positive=True)
        temp = number(row, 'temperatura_C', optional=True)
        points = sorted(grouped_points[cid], key=lambda p:p[0])
        if len(points) < 3:
            fail(row, f'{cid} requiere al menos tres puntos Q–H.')
        if len({p[0] for p in points}) != len(points):
            fail(row, f'caudales repetidos en {cid}.')
        q, h, eta = map(list, zip(*points))
        origin = row['eficiencia_origen'] or 'no_especificada'
        curve_map[cid] = dict(bomba_id=bid, Q=q, H=h, eta=eta, rpm=rpm,
            diameter=diameter, temp=temp, fluid_id=fid, system_id=sid, eta_origin=origin,
            type=row['tipo_dato'], source=row['fuente'] or pump_map[bid]['source'],
            notes=row['observaciones'])
    for bid in pumps:
        if not any(c['bomba_id'] == bid for c in curve_map.values()):
            warnings.append(f"{bid}: bomba registrada sin curvas QH; no se muestra en el selector hasta completar su curva.")
    revision = hashlib.sha256()
    for name in SCHEMA:
        revision.update((folder / f'{name}.csv').read_bytes())
    return dict(pumps=pump_map, curves=curve_map, fluids=fluid_map, systems=system_map,
                warnings=warnings, revision=revision.hexdigest()[:16])
