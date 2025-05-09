from datetime import datetime
import pywhatkit
import pyperclip
import pyautogui
import warnings
import time

warnings.filterwarnings("ignore")


class BotWhatsapp:

    def __init__(
        self,
        group_id: str = 'FGG3ONzJ3MjBa0XuaMIXGy',          
        wait_time: int = 20,
        tab_close: bool = False,  # No cerrar para pegar mensaje después
        delay_minutos: int = 1,
    ):
        self.group_id = group_id
        self.mensaje_fin = (
            "\n\n\nEste es un mensaje enviado automáticamente,"
            "\nAtentamente equipo de Smart Factory AGPsglass Colombia"
        )
        self.wait_time = wait_time
        self.tab_close = tab_close
        self.delay_minutos = delay_minutos

    def enviar_mensaje(self, texto: str):
        """
        Abre el grupo de WhatsApp Web, espera que cargue,
        y pega el mensaje con pyperclip (emojis y tildes incluidos).
        """
        mensaje_completo = texto + self.mensaje_fin

        try:
            print(f"Abriendo grupo {self.group_id} en WhatsApp Web…")
            # Abre el grupo usando mensaje temporal
            pywhatkit.sendwhatmsg_to_group_instantly(
                self.group_id,
                "",  # texto temporal que luego será reemplazado
                wait_time=self.wait_time,
                tab_close=False 
            )

            # Espera a que cargue WhatsApp Web y el chat esté activo
            print("Esperando que cargue WhatsApp Web...")
            time.sleep(10)

            # Reemplaza mensaje usando portapapeles
            pyperclip.copy(mensaje_completo)
            pyautogui.hotkey("ctrl", "a")  # Selecciona texto anterior
            time.sleep(0.5)
            pyautogui.hotkey("ctrl", "v")  # Pega el nuevo mensaje
            time.sleep(0.5)
            pyautogui.press("enter")      # Envía el mensaje

            print("Mensaje enviado correctamente.")
            
            if self.tab_close:
                time.sleep(1)
                pyautogui.hotkey("ctrl", "w")
                print("🗂️ Pestaña cerrada.")

        except Exception as e:
            print(f"Error al enviar mensaje al grupo {self.group_id}: {e}")
