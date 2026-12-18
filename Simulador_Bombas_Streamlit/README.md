# Simulador interactivo de bombas centrífugas

Aplicación Streamlit que reproduce los modelos de los notebooks de Zhou (2013), Anton (2022), Xue (2022) y Carranza (1985), con catálogo extensible mediante CSV.

## Estructura obligatoria

```text
Entrega_Completa_Simulador_Bombas/
├── Base_Datos_CSV/
│   ├── bombas.csv
│   ├── curvas.csv
│   ├── puntos_curva.csv
│   ├── fluidos.csv
│   ├── sistemas.csv
│   ├── tramos_tuberia.csv
│   └── LEEME.txt
├── Simulador_Bombas_Streamlit/
│   ├── app.py
│   ├── catalogo.py
│   ├── motor.py
│   ├── test_catalogo.py
│   ├── requirements.txt
│   └── README.md
└── Notebooks_Originales/
```

`app.py` es la interfaz; `catalogo.py` carga y valida las relaciones de los seis CSV; `motor.py` contiene los métodos matemáticos. No hay curvas de catálogo codificadas en Python. Las seis bombas y sus 69 puntos están en los CSV.

## Ejecutar localmente

1. Descomprimir todo el paquete.
2. Instalar Python 3.10 o superior. Abra la terminal en la carpeta superior (la que contiene Base_Datos_CSV y Simulador_Bombas_Streamlit).
3. Ejecutar:

```bash
python -m venv .venv
```

Activar en Windows PowerShell: `.venv\Scripts\Activate.ps1`. En macOS/Linux: `source .venv/bin/activate`.

```bash
pip install -r Simulador_Bombas_Streamlit/requirements.txt
streamlit run Simulador_Bombas_Streamlit/app.py
```

Abrir la URL local (normalmente http://localhost:8501). También puede ejecutar desde la carpeta de aplicación con `streamlit run app.py`; la ruta de los datos es independiente del directorio de trabajo.

## Añadir una bomba o curva sin tocar Python

1. En `bombas.csv`, agregar la bomba con ID único (omitir este paso si ya existe).
2. En `curvas.csv`, agregar al menos una curva QH con ID único, bomba_id, rpm, fuente y, de ser posible, fluido y sistema de referencia.
3. En `puntos_curva.csv`, agregar mínimo tres Q–H distintos con el mismo curva_id. Eficiencia opcional.
4. Agregar propiedades del nuevo fluido e instalación en los CSV relacionados si no existen.
5. Guardar los archivos en UTF-8, separados por comas y con punto decimal.
6. Pulsar **Recargar catálogo CSV**. Seleccionar la nueva bomba y curva. La edición de la tabla en pantalla no modifica los archivos.

Consulte `Base_Datos_CSV/LEEME.txt` para las cabeceras, modelos y unidades. Las referencias incorrectas, identificadores duplicados, caudales repetidos y parámetros inválidos se reportan con archivo y fila.

## Publicación

Subir **ambas carpetas completas**, Base_Datos_CSV y Simulador_Bombas_Streamlit, a la raíz del repositorio de GitHub. En Streamlit Community Cloud, seleccionar el repositorio, rama y archivo principal `Simulador_Bombas_Streamlit/app.py`. Conservar las carpetas hermanas. Los notebooks no son necesarios para ejecutar la app. Para actualizar el catálogo publicado, subir los CSV actualizados al repositorio; no se requiere editar Python, pero sí desplegar/sincronizar los archivos en el servidor.

## Pruebas

```bash
python Simulador_Bombas_Streamlit/test_catalogo.py
```

Las pruebas comprueban los 18 resultados Q-H de referencia (6 bombas × 3 métodos), la adición de una bomba con dos curvas en una copia temporal de los CSV, las referencias incorrectas y valores duplicados, y el manejo de eficiencia ausente. Se verificó también la interfaz Streamlit con AppTest para los 18 casos de referencia.

## Alcance

- Interpolación lineal y PCHIP; ajuste cuadrático; búsqueda de una única intersección estable en el intervalo de caudal.
- Darcy–Weisbach para tramos en serie y diferencia de presión opcional; modelo histórico de Carranza para sus ramales y válvulas.
- La temperatura es informativa: no existe corrección automática de propiedades ni de curvas por viscosidad o velocidad. Los CSV deben contener propiedades a las condiciones de operación.
- Eficiencia del 60 % de Carranza: supuesto de diseño, no medida. Si falta eficiencia, no se inventa.
- Potencia y NPSHr son campos de almacenamiento opcionales, no modelos de cálculo activos. No se implementan redes generales en paralelo, análisis de cavitación ni optimización del BEP.
- Herramienta académica preliminar, no sustituye hojas técnicas ni validación de ingeniería.
