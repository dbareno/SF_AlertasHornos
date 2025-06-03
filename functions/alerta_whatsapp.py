import requests

class BotWhatsapp:
    def __init__(self, url_api="http://localhost:3000/api/mensaje", grupo=None, numero=None):
        """
        Inicializa el bot de WhatsApp.
        - Puedes especificar grupo (por nombre) o número (formato internacional sin '+' 
        ejemplo numero="57300XXXXXXX")
        """
        self.url_api = url_api
        self.grupo = grupo
        self.numero = numero
        self.mensaje_fin = (
            "\n\n\nEste es un mensaje enviado automáticamente,"
            "\nAtentamente equipo de Smart Factory AGPsglass Colombia"
        )

    def enviar_mensaje(self, texto: str):
        mensaje_completo = texto + self.mensaje_fin

        payload = {"mensaje": mensaje_completo}

        if self.grupo:
            payload["grupo"] = self.grupo
        elif self.numero:
            payload["numero"] = self.numero
        else:
            raise ValueError("Debes proporcionar un grupo o un número")

        try:
            response = requests.post(self.url_api, json=payload)
            if response.status_code == 200:
                print("Mensaje enviado correctamente.")
            else:
                print(f"Error del servidor: {response.status_code} - {response.text}")
        except Exception as e:
            print(f"Error al enviar mensaje: {e}")
