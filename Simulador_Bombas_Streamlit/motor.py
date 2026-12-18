import numpy as np
from scipy.interpolate import interp1d, PchipInterpolator
from scipy.optimize import brentq, minimize_scalar

GPM_TO_M3H = 0.22712470704
PSI_TO_PA = 6894.757293
G = 9.81

def make_curve(q_data, h_data, method):
    q_data = np.asarray(q_data, dtype=float)
    h_data = np.asarray(h_data, dtype=float)
    order = np.argsort(q_data)
    q_data, h_data = q_data[order], h_data[order]
    if len(q_data) < 3:
        raise ValueError("Se requieren al menos tres puntos para construir la curva.")
    if len(np.unique(q_data)) != len(q_data):
        raise ValueError("Los valores de caudal deben ser únicos.")
    if method == "Cuadrático":
        coeff = np.polyfit(q_data, h_data, 2)
        return lambda q: np.polyval(coeff, q), coeff
    if method == "Lineal":
        f = interp1d(q_data, h_data, bounds_error=False, fill_value=np.nan)
        return lambda q: float(f(q)) if np.ndim(q)==0 else f(q), None
    f = PchipInterpolator(q_data, h_data, extrapolate=False)
    return lambda q: float(f(q)) if np.ndim(q)==0 else f(q), None

def system_darcy(q, rho, mu, L, D, dz, roughness, K):
    q = max(float(q), 0.0)  # m3/h
    velocity = 4*(q/3600)/(np.pi*D**2)
    reynolds = rho*abs(velocity)*D/mu
    if reynolds == 0:
        return dz
    f = 64/reynolds
    if reynolds >= 2300:
        f_turb = 0.25/(np.log10(roughness/(3.7*D)+5.74/(reynolds**0.9))**2)
        blend = min(1.0, (reynolds-2300)/1700)
        f = (1-blend)*f + blend*f_turb
    return dz + (f*L/D + K)*velocity**2/(2*G)

def system_carranza(q, rho, sg, A, B, branches):
    q_gpm = max(float(q), 0.0)/GPM_TO_M3H
    C = np.array([float(b["C (psi)"]) for b in branches])
    resistance = np.array([
        float(b["R (psi/GPM²)"])/(float(b["Fracción"])**2)
        + sg/(float(b["Cv"])**2)
        for b in branches
    ])
    if q_gpm <= 0:
        pd = float(np.min(C))
    else:
        def branch_flow(p):
            return np.sqrt(np.maximum(p-C, 0)/resistance)
        upper = float(np.max(C + resistance*q_gpm**2) + 1.0)
        pd = brentq(lambda p: float(np.sum(branch_flow(p))-q_gpm),
                    float(np.min(C)), upper)
    ps = A - B*q_gpm**2
    return (pd-ps)*PSI_TO_PA/(rho*G)

def find_stable_operating_point(q_data, pump_curve, system_curve):
    qmin, qmax = float(np.min(q_data)), float(np.max(q_data))
    grid = np.unique(np.r_[np.linspace(qmin, qmax, 1001), q_data])
    F = lambda q: float(pump_curve(q) - system_curve(q))
    vals = np.array([F(q) for q in grid])
    roots = list(grid[np.abs(vals) < 1e-8])
    for a, b, fa, fb in zip(grid[:-1], grid[1:], vals[:-1], vals[1:]):
        if np.isfinite(fa) and np.isfinite(fb) and fa*fb < 0:
            try:
                roots.append(brentq(F, a, b, xtol=1e-10))
            except ValueError:
                pass
    for i in range(1, len(grid)-1):
        if (np.isfinite(vals[i-1:i+2]).all()
            and abs(vals[i]) < min(abs(vals[i-1]), abs(vals[i+1]))
            and vals[i-1]*vals[i+1] > 0):
            result = minimize_scalar(lambda q: abs(F(q)),
                                     bounds=(grid[i-1], grid[i+1]),
                                     method="bounded")
            if result.fun < 1e-7:
                roots.append(float(result.x))
    unique = []
    for q in sorted(roots):
        if not unique or q-unique[-1] > 1e-5:
            unique.append(q)
    delta = 1e-5*(qmax-qmin)
    stable = []
    for q in unique:
        if qmin <= q-delta and q+delta <= qmax:
            if F(q-delta) > 0 > F(q+delta):
                stable.append(q)
    return stable[0] if len(stable) == 1 else np.nan, len(unique), len(stable)


def system_darcy_series(q, rho, mu, dz, p1, p2, segments):
    """Pérdidas de los tramos conectados en serie; presión en kPa."""
    pressure_head = 0.0 if p1 is None and p2 is None else (p2-p1)*1000/(rho*G)
    return dz + pressure_head + sum(
        system_darcy(q, rho, mu, t["L (m)"], t["D (m)"], 0,
                     t["ε (m)"], t["K"]) for t in segments
    )


def efficiency_at(q, q_data, eta_data):
    """Interpola solo entre puntos adyacentes conocidos, sin inventar datos."""
    if not np.isfinite(q):
        return np.nan
    match = np.flatnonzero(np.isclose(q_data, q, rtol=0, atol=1e-10))
    if len(match):
        return float(eta_data[match[0]])
    i = np.searchsorted(q_data, q)
    if i == 0 or i == len(q_data) or not np.isfinite(eta_data[i-1:i+1]).all():
        return np.nan
    return float(np.interp(q, q_data[i-1:i+1], eta_data[i-1:i+1]))
