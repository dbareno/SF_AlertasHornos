
#  Guía para Crear Funcionalidades Usando Git – Consola o GitHub Web

Este documento explica cómo colaborar en el repositorio usando **dos métodos**:

-  Consola (para usuarios con experiencia en Git)
-  Interfaz gráfica de GitHub (Para usuarios con menos conocimientos de Git)

---

## OPCIÓN 1: Usando Consola (Avanzado)

### 1. Clonar el repositorio

```bash
git clone https://github.com/AGP-CO-SmartFactory/SmartFactory_Alertas_Hornos.git
cd SmartFactory_Alertas_Hornos
```

### 2. Crear una nueva rama

```bash
git checkout -b nombre-de-tu-rama
# Ejemplo:
git checkout -b feature/auditor-curvado-H2
```

### 3. Realizar cambios, confirmar y subir

```bash
# Agregar los archivos modificados
git add .

# Confirmar los cambios con un mensaje
git commit -m "Agregada nueva auditoría para horno H2"

# Subir la rama
git push origin feature/auditor-curvado-H2
```

### 4. Crear el Pull Request (PR)

1. En GitHub, ir al repositorio.
2. Verás un botón que sugiere **"Compare & Pull Request"**.
3. Haz clic y completa el formulario.
4. Asegúrate que:
   - `base` sea `main`
   - `compare` sea tu rama
5. Haz clic en **Create Pull Request**.

---

## OPCIÓN 2: Usando Solo la Interfaz de GitHub

### 1. Entrar al repositorio

1. Abre el enlace del repositorio.
2. En la parte superior izquierda, haz clic donde dice `main`.

### 2. Crear una nueva rama desde la web

1. Escribe un nuevo nombre para tu rama, por ejemplo:
   ```
   nueva-funcionalidad-auditor
   ```
2. Haz clic en:
   > `Create branch: nueva-funcionalidad-auditor from 'main'`

### 3. Editar archivos

1. Abre el archivo que quieres cambiar.
2. Haz clic en el ícono ✏️ (editar).
3. Realiza tus cambios en el editor.
4. En "Commit changes":
   - Escribe un mensaje claro (ej: "Agregué nuevo auditor").
   - Elige: `Commit directly to the nueva-funcionalidad-auditor branch`.
   - Haz clic en **"Commit changes"**.

### 4. Crear el Pull Request

1. Haz clic en la pestaña **Pull Requests**.
2. Luego en **New Pull Request**.
3. Asegúrate de comparar `main` con tu nueva rama.
4. Verifica los cambios.
5. Haz clic en **"Create Pull Request"**.
6. Llena título y descripción.

---

## Recomendaciones Generales

- Una rama = una funcionalidad.
- Usa nombres de rama claros: `feature/`, `fix/`, `hotfix/`, etc.
- Describe bien los cambios en el Pull Request.
- No edites directamente en `main`.

---

## ¿Dudas?

Contacta al responsable del proyecto o revisa la documentación adicional en el repositorio (README.md).

