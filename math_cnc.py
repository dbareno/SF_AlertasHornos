# archivo sugerido: alcance_boquillas.py
# Python 3.9+ | Solo librería estándar.
# Modela el alcance de una boquilla de cono lleno sobre un plano inclinado,
# con dos variantes: (1) ideal sin arrastre y (2) con arrastre aerodinámico
# dependiente de Reynolds para gotas esféricas. Incluye búsqueda del ángulo
# de mayor alcance dentro del cono y barrido por presión.
#
# Notación clave:
#   h_m        : altura de la boquilla sobre el plano en x=0 [m]
#   theta_deg  : ángulo del eje de la boquilla vs. horizontal [°] (abajo = negativo)
#   alpha_deg  : ángulo de apertura total del cono [°]
#   beta_deg   : inclinación del plano receptor (desciende con x>0) [°]
#   K_gpm_psi12: K-factor de boquilla [gpm/psi^0.5]
#   P_psi      : presión en boquilla [psi]
#   d_orificio_m: diámetro de orificio [m]
#   d_gota_m   : diámetro representativo de gota (p. ej. d32) [m]
#   wind_ux_ms : viento horizontal +x [m/s]
#
# Salidas principales:
#   x_inicio_m : alcance del borde inferior del cono (theta - alpha/2)
#   x_fin_m    : alcance del eje del cono (theta)
#   x_max_m    : alcance máximo dentro del abanico angular [theta-α/2, theta+α/2]
#   phi_max_deg: ángulo dentro del cono que produce x_max_m

import math
from typing import Dict, Iterable, Tuple, Callable, List, Optional


# ---------------------- Constantes y conversiones ----------------------

def g() -> float:
    """Aceleración gravitatoria [m/s^2]."""
    return 9.81

def psi_to_pa(p_psi: float) -> float:
    """psi → Pa."""
    return p_psi * 6894.757293168

def pa_to_psi(p_pa: float) -> float:
    """Pa → psi."""
    return p_pa / 6894.757293168

def bar_to_psi(p_bar: float) -> float:
    """bar → psi."""
    return p_bar * 14.5037738

def psi_to_bar(p_psi: float) -> float:
    """psi → bar."""
    return p_psi / 14.5037738


# ---------------------- Caudal y velocidad en orificio ----------------------

def nozzle_Q_from_Ppsi(K_gpm_psi12: float, P_psi: float) -> float:
    """
    Caudal de boquilla [m^3/s] usando Q[gpm] = K * sqrt(P[psi]).
    """
    P_psi = max(P_psi, 0.0)
    Q_gpm = K_gpm_psi12 * math.sqrt(P_psi)
    return Q_gpm * 3.785411784e-3 / 60.0

def exit_velocity_from_pressure(
    K_gpm_psi12: float,
    P_psi: float,
    d_orificio_m: float
) -> float:
    """
    Velocidad media en el orificio [m/s] a partir de K, P y diámetro.
    """
    Q_m3s = nozzle_Q_from_Ppsi(K_gpm_psi12, P_psi)
    A = math.pi * (d_orificio_m/2.0)**2
    return Q_m3s / A if A > 0 else float("nan")


# ---------------------- Modelo ideal (sin arrastre) ----------------------

def _impacto_ideal_x(u0: float, h_m: float, phi_deg: float, beta_deg: float,
                     L0_m: float = 0.03, u_factor: float = 1.05) -> float:
    """
    Intersección x del tiro ideal con plano y = -x*tan(beta).
    Ajustes:
      - L0_m: longitud coherente previa (m). Origen se traslada L0 en dirección phi.
      - u_factor: factor de velocidad efectiva (>1 suaviza el modelo).
    """
    u = u0 * max(u_factor, 0.0)
    phi = math.radians(phi_deg)
    tb = math.tan(math.radians(beta_deg))
    # Origen virtual tras recorrer L0
    x0 = L0_m * math.cos(phi)
    y0 = h_m + L0_m * math.sin(phi)
    # y = y0 + u*sin(phi)*t - 0.5*g*t^2
    # x = x0 + u*cos(phi)*t
    a = 0.5 * g()
    b = u * (tb * math.cos(phi) - math.sin(phi))
    c = -y0 - x0 * tb
    disc = b*b - 4*a*c
    if disc < 0:
        return float("nan")
    t = (-b + math.sqrt(disc)) / (2*a)
    return x0 + u * math.cos(phi) * t

def alcance_ideal(
    K_gpm_psi12: float,
    P_psi: float,
    d_orificio_m: float,
    h_m: float,
    alpha_deg: float,
    theta_deg: float,
    beta_deg: float,
    L0_m: float = 0.03,
    u_factor: float = 1.05
) -> Dict[str, float]:
    """
    Alcance ideal para eje y borde inferior del cono.
    Retorna dict con u0, x_inicio_m, x_fin_m.
    """
    u0 = exit_velocity_from_pressure(K_gpm_psi12, P_psi, d_orificio_m)
    x_axis = _impacto_ideal_x(u0, h_m, theta_deg, beta_deg, L0_m=L0_m, u_factor=u_factor)
    x_edge = _impacto_ideal_x(u0, h_m, theta_deg - alpha_deg/2.0, beta_deg, L0_m=L0_m, u_factor=u_factor)
    return {"modelo":"ideal","P_psi":P_psi,"u0_m_s":u0,"x_inicio_m":x_edge,"x_fin_m":x_axis}


# ---------------------- Modelo con arrastre (gotas) ----------------------

def cd_sphere(Re: float) -> float:
    """
    Coeficiente de arrastre para esfera en aire.
    Correlación Schiller-Naumann con saturación inercial en 0.44.
    Válida ~ 1e-2 < Re < 2e5.
    """
    if Re < 1e-6:
        return 0.0
    Cd_sn = 24.0 / Re * (1.0 + 0.15 * Re**0.687)
    return max(0.44, Cd_sn)

def _impacto_con_arrastre(
    u0: float,
    h_m: float,
    phi_deg: float,
    beta_deg: float,
    d_gota_m: float,
    wind_ux_ms: float,
    rho_air: float,
    rho_liq: float,
    mu_air: float,
    dt: float,
    tmax: float,
    cd_func: Callable[[float], float],
    Cd_factor: float = 0.65,   # menos arrastre → menos conservador
    L0_m: float = 0.03,        # longitud coherente previa (≈ 6 diámetros de 5 mm)
    u_factor: float = 1.05     # velocidad efectiva ligeramente mayor
) -> float:
    """
    Integra trayectoria con:
      - Cd reducido por Cd_factor (<1),
      - origen desplazado una longitud coherente L0 en dirección phi,
      - velocidad inicial u0 amplificada por u_factor.
    """
    u = u0 * max(u_factor, 0.0)
    phi = math.radians(phi_deg)
    # Origen virtual tras L0
    x, y = L0_m * math.cos(phi), h_m + L0_m * math.sin(phi)
    vx, vy = u * math.cos(phi), u * math.sin(phi)
    tanb = math.tan(math.radians(beta_deg))

    nsteps = max(1, int(tmax / dt))
    for _ in range(nsteps):
        vrx, vry = vx - wind_ux_ms, vy
        vr = math.hypot(vrx, vry)
        Re = rho_air * vr * d_gota_m / mu_air if vr > 0 else 0.0
        Cd = (cd_func(Re) if vr > 0 else 0.0) * max(min(Cd_factor, 1.0), 0.0)
        B = 3.0 * Cd * rho_air / (4.0 * rho_liq * d_gota_m) if d_gota_m > 0 else 0.0

        ax = -B * vr * vrx
        ay = -g() - B * vr * vry

        vx += ax * dt
        vy += ay * dt
        x_prev, y_prev = x, y
        x += vx * dt
        y += vy * dt

        f_prev = y_prev + x_prev * tanb
        f_curr = y + x * tanb
        if f_prev > 0.0 and f_curr <= 0.0:
            s = f_prev / (f_prev - f_curr + 1e-16)
            return x_prev + s * (x - x_prev)
        if y < -10.0:
            break

    return float("nan")


def alcance_con_arrastre(
    K_gpm_psi12: float,
    P_psi: float,
    d_orificio_m: float,
    h_m: float,
    alpha_deg: float,
    theta_deg: float,
    beta_deg: float,
    d_gota_m: float = 300e-6,
    wind_ux_ms: float = 0.0,
    rho_air: float = 1.2,
    rho_liq: float = 998.0,
    mu_air: float = 1.8e-5,
    dt: float = 1e-3,
    tmax: float = 3.0,
    cd_func: Callable[[float], float] = cd_sphere,
    Cd_factor: float = 0.65,
    L0_m: float = 0.03,
    u_factor: float = 1.05
) -> Dict[str, float]:
    """
    Alcance con arrastre para eje y borde inferior del cono.
    Retorna dict con u0, x_inicio_m, x_fin_m.
    """
    u0 = exit_velocity_from_pressure(K_gpm_psi12, P_psi, d_orificio_m)
    x_axis = _impacto_con_arrastre(u0, h_m, theta_deg, beta_deg, d_gota_m, wind_ux_ms,
                                   rho_air, rho_liq, mu_air, dt, tmax, cd_func,
                                   Cd_factor=Cd_factor, L0_m=L0_m, u_factor=u_factor)
    x_edge = _impacto_con_arrastre(u0, h_m, theta_deg - alpha_deg/2.0, beta_deg, d_gota_m, wind_ux_ms,
                                   rho_air, rho_liq, mu_air, dt, tmax, cd_func,
                                   Cd_factor=Cd_factor, L0_m=L0_m, u_factor=u_factor)
    return {"modelo":"arrastre","P_psi":P_psi,"u0_m_s":u0,"x_inicio_m":x_edge,"x_fin_m":x_axis}

# ---------------------- Búsqueda de alcance máximo en el cono ----------------------

def alcance_maximo_ideal(
    K_gpm_psi12: float,
    P_psi: float,
    d_orificio_m: float,
    h_m: float,
    alpha_deg: float,
    theta_deg: float,
    beta_deg: float,
    n_muestreo: int = 121
) -> Tuple[float, float]:
    """
    Máximo alcance dentro del abanico angular [theta-α/2, theta+α/2] sin arrastre.
    Devuelve (x_max_m, phi_max_deg).
    """
    u0 = exit_velocity_from_pressure(K_gpm_psi12, P_psi, d_orificio_m)
    phi_min = theta_deg - alpha_deg/2.0
    phi_max = theta_deg + alpha_deg/2.0
    x_best, phi_best = float("-inf"), None

    for i in range(n_muestreo):
        phi = phi_min + (phi_max - phi_min) * i / (n_muestreo - 1)
        x = _impacto_ideal_x(u0, h_m, phi, beta_deg)
        if x == x and x > x_best:  # descarta NaN
            x_best, phi_best = x, phi

    return x_best, float(phi_best) if phi_best is not None else float("nan")

def alcance_maximo_con_arrastre(
    K_gpm_psi12: float,
    P_psi: float,
    d_orificio_m: float,
    h_m: float,
    alpha_deg: float,
    theta_deg: float,
    beta_deg: float,
    d_gota_m: float = 300e-6,
    wind_ux_ms: float = 0.0,
    rho_air: float = 1.2,
    rho_liq: float = 998.0,
    mu_air: float = 1.8e-5,
    dt: float = 1e-3,
    tmax: float = 3.0,
    cd_func: Callable[[float], float] = cd_sphere,
    n_muestreo: int = 121,
    Cd_factor: float = 0.65,   # consistente con _impacto_con_arrastre y tu main
    L0_m: float = 0.03,
    u_factor: float = 1.05
) -> Tuple[float, float]:
    """
    Máximo alcance dentro del cono con arrastre y viento.
    Devuelve (x_max_m, phi_max_deg).

    Parámetros de suavizado:
      Cd_factor : multiplica C_d (0<Cd_factor<=1) para reducir arrastre efectivo.
      L0_m      : longitud coherente previa al atomizado [m].
      u_factor  : factor de velocidad efectiva (>1) en la salida.
    """
    # Velocidad de salida media
    u0 = exit_velocity_from_pressure(K_gpm_psi12, P_psi, d_orificio_m)

    # Barrido angular dentro del cono
    phi_min = theta_deg - alpha_deg/2.0
    phi_max = theta_deg + alpha_deg/2.0
    x_best, phi_best = float("-inf"), None

    for i in range(n_muestreo):
        phi = phi_min + (phi_max - phi_min) * i / (n_muestreo - 1)
        x = _impacto_con_arrastre(
            u0=u0,
            h_m=h_m,
            phi_deg=phi,
            beta_deg=beta_deg,
            d_gota_m=d_gota_m,
            wind_ux_ms=wind_ux_ms,
            rho_air=rho_air,
            rho_liq=rho_liq,
            mu_air=mu_air,
            dt=dt,
            tmax=tmax,
            cd_func=cd_func,
            Cd_factor=Cd_factor,   # pasa el factor correcto
            L0_m=L0_m,
            u_factor=u_factor
        )
        if x == x and x > x_best:   # ignora NaN y toma máximo
            x_best, phi_best = x, phi

    return x_best, float(phi_best) if phi_best is not None else float("nan")



# ---------------------- Barridos de presión ----------------------

def barrer_presion_psi(
    P_psi_list: Iterable[float],
    modelo: str,
    K_gpm_psi12: float,
    d_orificio_m: float,
    h_m: float,
    alpha_deg: float,
    theta_deg: float,
    beta_deg: float,
    **kwargs
) -> List[Dict[str, float]]:
    """
    Ejecuta alcance para una lista de presiones en psi.
    modelo ∈ {'ideal','arrastre'}. kwargs pasan al modelo de arrastre si aplica.
    """
    out = []
    for P in P_psi_list:
        if modelo == "ideal":
            out.append(
                alcance_ideal(K_gpm_psi12, P, d_orificio_m, h_m, alpha_deg, theta_deg, beta_deg)
            )
        elif modelo == "arrastre":
            out.append(
                alcance_con_arrastre(K_gpm_psi12, P, d_orificio_m, h_m, alpha_deg, theta_deg, beta_deg, **kwargs)
            )
        else:
            raise ValueError("modelo debe ser 'ideal' o 'arrastre'")
    return out

def barrer_presion_bar(
    P_bar_list: Iterable[float],
    **kwargs
) -> List[Dict[str, float]]:
    """
    Conveniencia: acepta presiones en bar y convierte a psi.
    Resto de parámetros idénticos a barrer_presion_psi (usar nombres).
    """
    P_psi_list = [bar_to_psi(p) for p in P_bar_list]
    return barrer_presion_psi(P_psi_list, **kwargs)


if __name__ == "__main__":
    # Visualización
    import matplotlib.pyplot as plt

    # ---------------- Parámetros de entrada ----------------
    # Hidráulica y geometría de la boquilla
    K = 0.316        # gpm/psi^0.5 (K-factor de la boquilla)
    d0 = 5e-3        # m, diámetro del orificio
    h = 0.40         # m, altura de la boquilla sobre el plano en x=0
    alpha = 80.0     # °, apertura total del cono lleno
    theta = -20.0    # °, inclinación del eje (negativo = hacia abajo)
    beta = 0.0       # °, inclinación del plano receptor (0 = horizontal)

    # Condiciones “menos conservadoras” para el modelo con arrastre
    d_gota = 700e-6  # m, tamaño representativo de gota (700 µm)
    wind = 0.5       # m/s, viento a favor dentro de la CNC
    Cd_factor = 0.60 # <1 reduce arrastre efectivo por blindaje del spray
    L0_m = 0.04      # m, longitud coherente previa a la atomización
    u_factor = 1.05  # factor de velocidad efectiva (>1)

    # Presiones a evaluar (bar)
    Pbar = [1, 2, 3, 4, 5, 6, 7]

    # ---------------- Cálculo y prints ----------------
    print("=== Alcance máximo dentro del cono (ideal vs arrastre ajustado) ===")
    print(f"Params arrastre: d_gota={d_gota*1e6:.0f} µm, viento={wind} m/s, "
          f"Cd_factor={Cd_factor}, L0={L0_m} m, u_factor={u_factor}")
    P_list, x_max_ideal, x_max_arr = [], [], []

    for p in Pbar:
        Ppsi = bar_to_psi(p)

        # Alcance máximo sin arrastre (ideal)
        xm_i, phi_i = alcance_maximo_ideal(
            K, Ppsi, d0, h, alpha, theta, beta
        )

        # Alcance máximo con arrastre ajustado
        xm_a, phi_a = alcance_maximo_con_arrastre(
            K, Ppsi, d0, h, alpha, theta, beta,
            d_gota_m=d_gota,
            wind_ux_ms=wind,
            Cd_factor=Cd_factor,
            L0_m=L0_m,
            u_factor=u_factor
        )

        print(f"{p:.1f} bar -> Ideal:   x_max={xm_i:.3f} m  (φ={phi_i:.1f}°)")
        print(f"           -> Arrastre: x_max={xm_a:.3f} m  (φ={phi_a:.1f}°)")
        print("-" * 64)

        P_list.append(p)
        x_max_ideal.append(xm_i)
        x_max_arr.append(xm_a)

    # ---------------- Gráfico ----------------
    plt.figure()
    plt.plot(P_list, x_max_ideal, 'o-', label="Ideal (sin arrastre)")
    plt.plot(P_list, x_max_arr, 's-', label="Con arrastre ajustado")
    plt.xlabel("Presión en boquilla [bar]")
    plt.ylabel("Alcance máximo dentro del cono [m]")
    plt.title("Alcance máximo vs presión (ideal vs arrastre ajustado)")
    plt.grid(True)
    plt.legend()
    plt.tight_layout()
    plt.show()
