import requests
import os

class BotWhatsapp:
    def __init__(self, url_api="http://192.168.2.112:3300/api/mensaje", grupo=None, numero=None):
        """
        Inicializa el bot de WhatsApp.
        - url_api: URL de la API del microservicio
        - grupo: Nombre del grupo de WhatsApp (opcional)
        - numero: Número en formato internacional sin '+' ej: "57300XXXXXXX" (opcional)
        """
        self.url_api = url_api
        self.grupo = grupo
        self.numero = numero
        self.mensaje_fin = (
            "\n\nEste es un mensaje enviado automáticamente,"
            "\nAtentamente equipo de Smart Factory AGPsglass Colombia"
        )

    def enviar_mensaje(self, texto: str, url_archivo: str = None, ruta_archivo_local: str = None):
        """
        Envía un mensaje de texto, con archivo por URL o archivo local.
        - texto: Texto a enviar.
        - url_archivo: URL pública del archivo a enviar (opcional).
        - ruta_archivo_local: Ruta absoluta del archivo local accesible por el contenedor (opcional).
        """
        mensaje_completo = texto + self.mensaje_fin if texto else ""

        payload = {"mensaje": mensaje_completo}

        if self.grupo:
            payload["grupo"] = self.grupo
        elif self.numero:
            payload["numero"] = self.numero
        else:
            raise ValueError("Debes proporcionar un grupo o un número")

        if url_archivo:
            payload["urlArchivo"] = url_archivo
        if ruta_archivo_local:
            payload["rutaArchivoLocal"] = ruta_archivo_local

        try:
            response = requests.post(self.url_api, json=payload)
            if response.status_code == 200:
                print(f"✅ Envío exitoso: {response.text}")
            else:
                print(f"❌ Error del servidor: {response.status_code} - {response.text}")
        except Exception as e:
            print(f"❌ Error al enviar mensaje: {e}")