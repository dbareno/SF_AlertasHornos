from utils.log_manager import LogManager
from email.message import EmailMessage
import smtplib

log_manager = LogManager()

class SendEmail:

    @log_manager.log_errors(sector = 'Enviar Email')
    def mail_supervisor(tabla_supervision):

        tabla_supervision = tabla_supervision.to_html(index=False, border=1, justify="center")
        print("Enviando correo...")
        remitente = "pcplanta@agpglass.com"

        mensaje = f"""
        <html>
        <head>
        <style>
        /* Estilos personalizados para el correo */
        body {{
            font-family: Arial, sans-serif;
            background-color: #f2f2f2;
            padding: 20px;
        }}
        .container {{
            background-color: #fff;
            border-radius: 10px;
            padding: 20px;
        }}
        h1 {{
            color: #333;
        }}
        .alert {{
            color: #ff0000;
            font-weight: bold;
        }}
        </style>
        </head>
        <body>
        <div class="container">
            <h1>Supervision - AGP sGlass</h1>
            <p>El reporte de la ultima hora en pulido retrofit es el siguiente:</p>
            <p>Detalles:</p>
            {tabla_supervision} 
            <p>Esto es un correo enviado automaticamente. Atentamente equipo de Smart Factory AGPsglass Colombia</p>
        </div>
        </body>
        </html>
        """
        email = EmailMessage()
        email["From"] = remitente
        destinatario = ["dbareno@agpglass.com", "opinto@agpglass.com"]
        email["Subject"] = "SmartFactory Supervision -  PULMAN"
        email.add_alternative(mensaje, subtype="html")

        smtp = smtplib.SMTP("smtp-mail.outlook.com", port=587)
        smtp.starttls()
        smtp.login(remitente, "AGPglass2021")
        smtp.sendmail(remitente, destinatario, email.as_string())
        smtp.quit()
        print("Email Enviado con exito..")
