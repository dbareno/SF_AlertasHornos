
# Sistema de Alarmas para Procesos de Hornos – Smart Factory

Este proyecto permite auditar automáticamente diferentes condiciones críticas en el proceso térmico de hornos industriales. Se generan alertas vía correo electrónico, WhatsApp, base de datos MongoDB y SQL para visualización y seguimiento desde Power BI / Power Apps.

---

## 1.  Descripción general

El sistema verifica condiciones como pérdida de datos, desviaciones de temperatura en curvado, y ausencia de registros. Permite generar alertas automatizadas que notifican a los responsables, ayudando a prevenir errores y mantener el control del proceso.

---

## 2.  Requisitos del sistema

- Python 3.9+
- Librerías necesarias: especificadas en `requirements.txt`
- Acceso a:
  - Servidor SQL de planta
  - Servidor MongoDB
  - Correo electrónico corporativo
  - API de WhatsApp (usando `whatsapp-web.js` o servicio configurado)

---

## 3.  Instalación

```bash
git clone https://github.com/mi-empresa/smartfactory-alarmas-hornos.git
cd smartfactory-alarmas-hornos
pip install -r requirements.txt
```

Crear o importar los archivos `.env` en la raíz con la siguiente estructura de forma individual y cargarlos a una carpeta en la raiz llamada data_loader:
Reemplazar DB por las conexiones mostradas en functions/sql_utilities:
```paths
_ENV_PATHS = {
        "COM":   os.path.join(os.path.dirname(__file__), "..", "data_loader", "comercial.env"),
        "CAL":   os.path.join(os.path.dirname(__file__), "..", "data_loader", "calendario.env"),
        "SF":    os.path.join(os.path.dirname(__file__), "..", "data_loader", "sf.env"),
        "SAP":   os.path.join(os.path.dirname(__file__), "..", "data_loader", "sap.env"),
        "MTTO":  os.path.join(os.path.dirname(__file__), "..", "data_loader", "mantenimiento.env"),
        "SFPRV": os.path.join(os.path.dirname(__file__), "..", "data_loader", "sf_prv.env"),
    }
```
Para mongo solicitar el host la database y la collection a SmartFactory


```env
# SQL
DB_USER=usuario
DB_PASSWORD=clave
DB_SERVER=servidor
DB_NAME=nombreBD
DB_DRIVER=ODBC Driver 17 for SQL Server

# Mongo
MONGO_HOST=ip:puerto
MONGO_DATABASE=SmartFactory
MONGO_COLLECTION=Errores
```

---

## 4. Cómo usar

Ejecutar cualquiera de los auditores directamente desde `main.py` o crear tareas automáticas:

```bash
python main.py AGUA 
python main.py GASP --tipo:medicion_insuficiente
python main.py PERDIDAS
python main.py TEMP 
python main.py NEGATIVOS
```

---

## 5. Tipos de alertas disponibles

| Auditor                          | Descripción                                                   |
|----------------------------------|---------------------------------------------------------------|
| `AuditorPerdidaDatos`           | Detecta si faltan registros en un rango horario               |
| `AuditorTemperaturaCurvado`     | Verifica si hay desviaciones entre setpoint y control         |
| `AuditorValoresEsfuerzos`       | Alerta si no se cumplen cantidades mínimas de medición        |
| `AuditorPruebasAgua     `       | Alerta si no se cumplen mediciones de piezas que lo requeran  |


---

## 6. Estructura del repositorio

```
smartfactory-alarmas-hornos/
│
├── data_loader/                  # Funciones auxiliares comunes
│   └── .env                      #variables de entorno (no se suben)
│
├── functions/                  # Funciones auxiliares comunes
│   ├── sql_utilities.py
│   ├── mongo_connector.py
│   ├── send_email.py
│   ├── alerta_whatsapp.py
│   ├── index.js               #servidor para envio de mensajes por whatsapp
│   ├── actuyalizador_alertas_activas.py   #Actualiza las alertas activas en la base de datos de SF para gestión mendiante powerapp
│   └── log_manager.py
│
├── auditores/                 # Módulos de auditoría específicos
│   ├── AuditorTemperaturaCurvado.py
│   ├── AuditorPerdidaDatos.py
│   └── AuditorValoresEsfuerzos.py
│
├── main.py                    # Script principal para ejecutar alarmas
└── README.md                  # Este documento
```

---

## 7. Cómo modificar o agregar nuevas alarmas

1. Crear una nueva clase heredando la lógica base de los auditores actuales.
2. Registrar errores con `LogManager()`.
3. Usar `SqlUtilities` para consultar SQL y `MongoConnector` para insertar resultados.
4. Notificar usando `SendEmail()` y `BotWhatsapp()`.

---

## 8. Conexiones externas

- **SQL Server**: Se accede usando credenciales seguras desde `.env`.
- **MongoDB**: Se usa para almacenar errores históricos.
- **Correo electrónico**: Se notifica con cuenta corporativa.
- **WhatsApp**: Las alertas llegan vía API o bot web configurado.

---

## 9. Soporte y contacto

Este proyecto está diseñado para operar de forma autónoma. Para soporte técnico o ajustes:

- Responsable: Diego Bareño  
- Correo: diego.bareno@agpglass.com  
- De no estar disponible contactar con IT

