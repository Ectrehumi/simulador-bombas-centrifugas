import streamlit as st
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from catalogo import load_catalog, CatalogError
from motor import (make_curve, system_carranza, system_darcy_series,
                   find_stable_operating_point, efficiency_at)

st.set_page_config(page_title="Simulador de bombas", page_icon="⚙️", layout="wide")
st.title("⚙️ Simulador interactivo de bombas centrífugas")
st.caption("Curvas de bomba y sistema, altura manométrica y punto de operación estable.")

with st.expander("Guía de uso y significado de las variables"):
    st.markdown("""
    1. Seleccione una bomba, su curva (velocidad y fuente) y la instalación.
    2. Revise el fluido, la curva Q–H y los parámetros del sistema; puede editarlos para esta simulación.
    3. Seleccione el método y pulse **Calcular simulación**.
    
    Q: caudal (m³/h); H: altura de fluido (m); ρ: densidad (kg/m³); μ: viscosidad dinámica (Pa·s).
    L y D: longitud y diámetro interno (m); Δz: desnivel (m); ε: rugosidad (m); K: pérdidas menores.
    El punto de operación es la intersección estable de las curvas, dentro del intervalo de datos Q–H.
    """)

st.sidebar.header("Base de datos")
st.sidebar.button("Recargar catálogo CSV", help="Vuelve a leer los seis archivos del servidor.")
try:
    catalog = load_catalog()
except (CatalogError, OSError) as exc:
    st.error(f"No se pudo cargar el catálogo CSV: {exc}")
    st.info("Corrija el archivo indicado en Base_Datos_CSV y vuelva a cargar. No se sustituyen datos inválidos por valores ocultos.")
    st.stop()

pumps, curves, fluids, systems = (catalog[k] for k in ("pumps", "curves", "fluids", "systems"))
rev = catalog["revision"]
st.sidebar.success(f"{len(pumps)} bombas · {len(curves)} curvas · {len(fluids)} fluidos · {len(systems)} sistemas")
for warning in catalog["warnings"]:
    st.sidebar.warning(warning)

st.sidebar.header("1. Selección de bomba")
pump_ids = [bid for bid in pumps if any(c["bomba_id"] == bid for c in curves.values())]
def pump_label(bid):
    if bid is None:
        return "Bomba personalizada"
    p = pumps[bid]
    return " · ".join(filter(None, [p["name"], p["model"], f"[{bid}]"]))
pump_id = st.sidebar.selectbox("Bomba", pump_ids + [None], format_func=pump_label, key=f"pump_{rev}")
pump_name = pump_label(pump_id)
curve_id = None
selected = None
if pump_id is not None:
    ids = [cid for cid, c in curves.items() if c["bomba_id"] == pump_id]
    def curve_label(cid):
        c = curves[cid]
        diameter = f" · Ø {c['diameter']:g} mm" if c["diameter"] is not None else ""
        return f"{c['rpm']:g} rpm{diameter} · {cid}"
    curve_id = st.sidebar.selectbox("Curva característica", ids, format_func=curve_label,
                                   key=f"curve_{rev}_{pump_id}")
    selected = curves[curve_id]
curve_key = f"{rev}_{curve_id or 'personal'}"

st.sidebar.header("2. Instalación y fluido")
system_ids = list(systems) + [None]
default_system = selected["system_id"] if selected else None
if default_system not in systems:
    default_system = None
system_id = st.sidebar.selectbox("Sistema de bombeo", system_ids,
    index=system_ids.index(default_system), key=f"system_{curve_key}",
    format_func=lambda sid: systems[sid]["name"] if sid is not None else "Darcy–Weisbach personalizado")
system = systems.get(system_id)
system_key = f"{curve_key}_{system_id or 'personal'}"
use_carranza = system is not None and system["model"] == "carranza"
default_fluid = (system or {}).get("fluid_id") or (selected or {}).get("fluid_id")
fluid_ids = list(fluids) + [None]
fluid_id = st.sidebar.selectbox("Fluido", fluid_ids, index=fluid_ids.index(default_fluid) if default_fluid in fluids else len(fluid_ids)-1,
    format_func=lambda fid: f"{fluids[fid]['name']} [{fid}]" if fid is not None else "Personalizado", key=f"fluid_{system_key}")
fp = fluids.get(fluid_id, dict(rho=None, mu=None, T=None, SG=None, source="", notes=""))
fluid_key = f"{system_key}_{fluid_id or 'personal'}"
if selected and selected["fluid_id"] and selected["fluid_id"] != fluid_id:
    st.sidebar.warning("El fluido seleccionado no coincide con el fluido de la curva de catálogo. No se corrige la curva por viscosidad.")
if fp["source"]:
    st.sidebar.caption(f"Fuente del fluido: {fp['source']}")
if fp["notes"]:
    st.sidebar.caption(fp["notes"])
rho = st.sidebar.number_input("Densidad ρ (kg/m³)", min_value=0.01, value=fp["rho"], step=1.0, key=f"rho_{fluid_key}")
mu = st.sidebar.number_input("Viscosidad μ (Pa·s)", min_value=1e-8, value=fp["mu"], format="%.8f", key=f"mu_{fluid_key}")
temp = st.sidebar.number_input("Temperatura (°C)", value=fp["T"], step=1.0, key=f"temp_{fluid_key}")
sg = None
if use_carranza:
    sg = st.sidebar.number_input("Gravedad específica SG", min_value=0.001, value=fp["SG"], format="%.5f", key=f"sg_{fluid_key}")
if rho is None or mu is None:
    st.sidebar.warning("Complete densidad y viscosidad; los valores ausentes no se reemplazan por cero.")

st.header("Datos de la bomba")
if selected:
    q_default, h_default, eta_default = selected["Q"], selected["H"], selected["eta"]
    st.info(f"**{pump_name}** · {selected['rpm']:g} rpm · Fuente: {selected['source'] or 'No indicada'}.")
    if selected["notes"]: st.caption(selected["notes"])
    if selected["eta_origin"] == "diseno_supuesto":
        eta_label = "Eficiencia de diseño supuesta"
        st.warning("La eficiencia de diseño es un supuesto del notebook, no una medición.")
    else:
        eta_label = "Eficiencia ingresada"
else:
    q_default, h_default, eta_default = [0.,5.,10.,15.,20.,25.], [30.,29.,27.,24.,20.,15.], [np.nan]*6
    eta_label = "Eficiencia ingresada"
    st.info("Valores Q–H de ejemplo, no datos de catálogo. Reemplácelos por su curva real.")
pump_df = pd.DataFrame({"Q (m³/h)":q_default, "H (m)":h_default, "Eficiencia (%)":eta_default}, dtype=float)
edited_pump = st.data_editor(pump_df, num_rows="dynamic", use_container_width=True, key=f"points_{curve_key}")
st.caption("Q y H son obligatorios (mínimo tres caudales únicos). La eficiencia puede quedar vacía; no se calcula donde no hay datos adyacentes. Las ediciones de pantalla no alteran los CSV.")

st.header("Parámetros del sistema")
if system and system["notes"]:
    st.caption(system["notes"])
if use_carranza:
    st.caption("Modelo de Carranza: presiones en psi, caudales internos en US GPM y ramales con Cv.")
    cols = st.columns(2)
    A = cols[0].number_input("A (psi)", value=system["A"], step=0.1, key=f"A_{system_key}")
    B = cols[1].number_input("B (psi/GPM²)", min_value=0.0, value=system["B"], format="%.6f", key=f"B_{system_key}")
    branches_df = pd.DataFrame(system["branches"])
    branches = st.data_editor(branches_df, num_rows="dynamic", use_container_width=True,
                              key=f"branches_{system_key}").to_dict("records")
else:
    # El caso personalizado usa valores de ejemplo editables; las instalaciones de catálogo provienen del CSV.
    preset = system or dict(dz=28., p1=None, p2=None, segments=[{"Tramo":"Ejemplo","L (m)":100.,"D (m)":0.10,"ε (m)":4.6e-5,"K":4.}])
    st.caption("Darcy–Weisbach; los tramos se suman en serie. No admite redes generales en paralelo.")
    if system is None:
        st.info("Instalación personalizada: parámetros iniciales de ejemplo.")
    dz = st.number_input("Desnivel Δz (m)", value=preset["dz"], step=1.0, key=f"dz_{system_key}")
    use_pressure = st.checkbox("Incluir diferencia de presión entre extremos", value=preset["p1"] is not None, key=f"pressure_{system_key}")
    p1=p2=None
    if use_pressure:
        c1,c2=st.columns(2)
        p1=c1.number_input("Presión succión (kPa abs.)", min_value=0., value=preset["p1"], key=f"p1_{system_key}")
        p2=c2.number_input("Presión descarga (kPa abs.)", min_value=0., value=preset["p2"], key=f"p2_{system_key}")
    segments = st.data_editor(pd.DataFrame(preset["segments"]), num_rows="dynamic", use_container_width=True,
                              key=f"segments_{system_key}").to_dict("records")

method = st.selectbox("Método de interpolación", ["Cuadrático", "Lineal", "PCHIP"], index=2)
run = st.button("Calcular simulación", type="primary", use_container_width=True)

if run:
    try:
        if len(edited_pump) < 3:
            raise ValueError("Ingrese al menos tres puntos de la curva de la bomba.")
        if edited_pump[["Q (m³/h)", "H (m)"]].isnull().any().any():
            raise ValueError("Complete Q y H o elimine las filas vacías. La eficiencia es opcional.")
        q_data = edited_pump["Q (m³/h)"].to_numpy(dtype=float)
        h_data = edited_pump["H (m)"].to_numpy(dtype=float)
        eta_data = edited_pump["Eficiencia (%)"].to_numpy(dtype=float)
        if not np.isfinite(q_data).all() or not np.isfinite(h_data).all() or np.any(q_data < 0) or np.any(h_data < 0):
            raise ValueError("Caudales y alturas deben ser valores no negativos.")
        if np.isinf(eta_data).any() or np.any((eta_data < 0) | (eta_data > 100)):
            raise ValueError("La eficiencia debe estar entre 0 y 100 %.")
        if rho is None or mu is None or not np.isfinite([rho, mu]).all() or rho <= 0 or mu <= 0:
            raise ValueError("La densidad y la viscosidad deben ser mayores que cero.")
        if use_carranza:
            if sg is None or not np.isfinite(sg) or sg <= 0:
                raise ValueError("Ingrese una gravedad específica positiva para Carranza.")
            if len(branches) == 0:
                raise ValueError("El modelo Carranza requiere al menos un ramal.")
            for b in branches:
                if not np.isfinite([b["Fracción"], b["Cv"], b["C (psi)"], b["R (psi/GPM²)"]]).all() or float(b["Fracción"]) <= 0 or float(b["Cv"]) <= 0 or float(b["R (psi/GPM²)"]) < 0:
                    raise ValueError("Revise fracciones, Cv y resistencias de los ramales.")
            if not np.isclose(sum(float(b["Fracción"]) for b in branches), 1.0, atol=0.03):
                st.warning("Las fracciones de los ramales no suman 1. Se conservarán los valores ingresados.")
            system_curve = lambda q: system_carranza(q, rho, sg, A, B, branches)
        else:
            if not segments:
                raise ValueError("Ingrese al menos un tramo en serie.")
            if use_pressure and (p1 is None or p2 is None or not np.isfinite([p1, p2]).all() or min(p1,p2)<0):
                raise ValueError("Ingrese ambas presiones absolutas válidas.")
            for t in segments:
                vals = [t["L (m)"], t["D (m)"], t["ε (m)"], t["K"]]
                if not np.isfinite(vals).all() or vals[0] <= 0 or vals[1] <= 0 or min(vals[2:]) < 0:
                    raise ValueError("Revise L, D, rugosidad y K en los tramos.")
            system_curve = lambda q: system_darcy_series(q, rho, mu, dz, p1 if use_pressure else None, p2 if use_pressure else None, segments)

        order = np.argsort(q_data)
        q_data, h_data, eta_data = q_data[order], h_data[order], eta_data[order]
        if len(np.unique(q_data)) != len(q_data):
            raise ValueError("No se permiten caudales duplicados.")
        pump_curve, coeff = make_curve(q_data, h_data, method)
        qop, nroots, nstable = find_stable_operating_point(q_data, pump_curve, system_curve)

        st.subheader("Resultados de la simulación")
        if np.isfinite(qop):
            hop = float(pump_curve(qop))
            hsys = float(system_curve(qop))
            eta_op = efficiency_at(qop, q_data, eta_data)
            c1,c2,c3,c4 = st.columns(4)
            c1.metric("Caudal de operación", f"{qop:.4f} m³/h")
            c2.metric("Altura manométrica", f"{hop:.4f} m")
            c3.metric("Altura del sistema", f"{hsys:.4f} m")
            c4.metric("Eficiencia en operación", f"{eta_op:.2f} %" if np.isfinite(eta_op) else "No disponible")
            st.success("Se encontró un punto de operación estable dentro del rango de datos de la bomba.")
        else:
            st.error("No se encontró una única raíz estable dentro del rango de caudales ingresado. Revise la curva, los datos del sistema y el método de interpolación.")
            st.write(f"Raíces detectadas: {nroots}; raíces estables: {nstable}.")
            hop = np.nan
            eta_op = np.nan

        q_plot = np.linspace(float(np.min(q_data)), float(np.max(q_data)), 500)
        h_pump = np.array([pump_curve(q) for q in q_plot], dtype=float)
        h_system = np.array([system_curve(q) for q in q_plot], dtype=float)

        fig, ax = plt.subplots(figsize=(10, 5.5))
        ax.plot(q_data, h_data, "o", label="Datos de bomba")
        ax.plot(q_plot, h_pump, label=f"Curva de bomba ({method})", linewidth=2)
        ax.plot(q_plot, h_system, "--", label="Curva del sistema", linewidth=2)
        if np.isfinite(qop):
            ax.scatter([qop], [hop], marker="X", s=130, label="Punto de operación", zorder=5)
            ax.annotate(f"Q = {qop:.3f} m³/h\nH = {hop:.3f} m", (qop, hop),
                        xytext=(10, 12), textcoords="offset points")
        ax.set_xlabel("Caudal Q (m³/h)")
        ax.set_ylabel("Altura manométrica H (m)")
        ax.set_title("Curva característica de la bomba y curva del sistema")
        ax.grid(True, alpha=0.3)
        ax.legend()
        st.pyplot(fig, use_container_width=True)
        plt.close(fig)

        fig2, ax2 = plt.subplots(figsize=(9, 4))
        ax2.plot(q_data, eta_data, "o-", label=eta_label)
        if np.isfinite(qop) and np.isfinite(eta_op):
            ax2.scatter([qop], [eta_op], marker="X", s=100, label="Eficiencia en operación")
        ax2.set_xlabel("Caudal Q (m³/h)")
        ax2.set_ylabel("Eficiencia (%)")
        ax2.set_ylim(0, 105)
        ax2.set_title("Curva de eficiencia")
        ax2.grid(True, alpha=0.3)
        ax2.legend()
        if np.isfinite(eta_data).any():
            st.pyplot(fig2, use_container_width=True)
        else:
            st.info("No hay datos de eficiencia para esta curva.")
        plt.close(fig2)

        if coeff is not None:
            a2, a1, a0 = coeff
            st.markdown("**Ecuación cuadrática ajustada**")
            st.latex(rf"H(Q) = {a2:.8g}Q^2 {a1:+.8g}Q {a0:+.8g}")
        if np.isfinite(qop):
            st.markdown("**Comprobación del punto de operación**")
            st.write(f"H_bomba(Qop) = {hop:.6f} m")
            st.write(f"H_sistema(Qop) = {hsys:.6f} m")
            st.write(f"Diferencia = {abs(hop-hsys):.3e} m")

        result_df = pd.DataFrame({
            "Bomba": [pump_name] * 4, "Curva": [curve_id or "Personalizada"] * 4, "Sistema": [system_id or "Personalizado"] * 4, "Método": [method] * 4,
            "Magnitud":["Caudal de operación","Altura manométrica de operación","Altura del sistema en Qop","Eficiencia interpolada"],
            "Resultado":[qop, hop, hsys if np.isfinite(qop) else np.nan, eta_op],
            "Unidad":["m³/h","m","m","%"]
        })
        st.download_button("Descargar resultados CSV", result_df.to_csv(index=False).encode("utf-8-sig"),
                           file_name="resultados_simulacion_bomba.csv", mime="text/csv")
        if use_carranza:
            st.caption("En el modelo Carranza se mantienen las ecuaciones de presión del notebook: A y B para la presión de succión y C, R y Cv para los ramales.")
        else:
            st.caption("La curva del sistema utiliza Darcy-Weisbach y el factor de fricción del código original, con transición suavizada entre régimen laminar y turbulento.")
        st.warning("Interpretación: el punto calculado es el punto de operación estable. No equivale necesariamente al punto de máxima eficiencia (BEP). El notebook original no implementa una optimización independiente del BEP.")
    except Exception as exc:
        st.error(f"No se pudo completar la simulación: {exc}")

st.divider()
st.caption("Versión con catálogo CSV integrado, adaptada de los dos notebooks proporcionados. Verifique la procedencia y unidades de los datos de catálogo antes de utilizar resultados en diseño real.")
