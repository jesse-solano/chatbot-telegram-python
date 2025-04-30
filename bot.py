import telebot
import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv
import os
import requests
import time

load_dotenv()

# Cargar variables de entorno
TOKEN = os.getenv('MYTOKEN')
DB_HOST = os.getenv('DB_HOST')
DB_USER = os.getenv('DB_USER')
DB_PASSWORD = os.getenv('DB_PASSWORD')
DB_NAME = os.getenv('DB_NAME')

bot = telebot.TeleBot(TOKEN)

# Diccionario para almacenar el estado de la conversación de cada usuario
user_state = {}
user_cart = {}
user_info = {}

# Información de PagoMóvil
PAGOMOVIL_BANCO = "Banplus"
PAGOMOVIL_CEDULA = "5416186"
PAGOMOVIL_TELEFONO = "0414-1520937"

# Conexión a la base de datos
def create_connection():
    try:
        connection = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USER,
            password=DB_PASSWORD,
            database=DB_NAME
        )
        if connection.is_connected():
            print("Conexión exitosa a la base de datos")
            return connection
    except Error as e:
        print(f"Error al conectarse a la base de datos: {e}")
        return None

# Función para obtener menú
def get_menu():
    connection = create_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT nombre, categoria, precio, disponible FROM productos WHERE disponible > 0")
    products = cursor.fetchall()
    cursor.close()
    connection.close()
    menu = "Nuestro Menú:\n\n"
    for product in products:
        menu += f"{product[0]} ({product[1]}): ${product[2]} - Disponibles: {product[3]}\n"
    return menu

# Función para obtener sabores disponibles
def get_flavors():
    connection = create_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT nombre, categoria, disponible FROM sabores")
    flavors = cursor.fetchall()
    cursor.close()
    connection.close()
    flavor_list = "Sabores disponibles de pasteles:\n\n"
    for flavor in flavors:
        status = "Disponible" if flavor[2] else "No disponible"
        flavor_list += f"- {flavor[0]} ({flavor[1]}): {status}\n"
    return flavor_list

# Función para combinar menú y sabores
def get_combined_menu():
    menu = get_menu()
    flavors = get_flavors()
    combined_menu = f"{menu}\n{flavors}"
    return combined_menu

# Función para verificar o crear cliente
def verify_or_create_client(user_id):
    connection = create_connection()
    cursor = connection.cursor()
    
    try:
        cursor.execute("SELECT id_cliente FROM clientes WHERE id_cliente = %s", (user_id,))
        client = cursor.fetchone()
        if not client:
            cursor.execute("INSERT INTO clientes (id_cliente) VALUES (%s)", (user_id,))
            connection.commit()
    except mysql.connector.Error as err:
        if err.errno == 1062:  # Código de error para entrada duplicada
            print("Duplicate entry for id_cliente. Resetting auto-increment sequence.")
            cursor.execute("SELECT MAX(id_cliente) FROM clientes")
            max_id = cursor.fetchone()[0]
            cursor.execute(f"ALTER TABLE clientes AUTO_INCREMENT = {max_id + 1}")
            connection.commit()
            cursor.execute("INSERT INTO clientes (id_cliente) VALUES (%s)", (user_id,))
            connection.commit()
        else:
            print(f"An unexpected error occurred: {err}")
    finally:
        cursor.close()
        connection.close()

# Función para guardar pedido en la base de datos y actualizar inventario
def save_order(user_id):
    verify_or_create_client(user_id)  # Verificar o crear cliente
    connection = create_connection()
    cursor = connection.cursor()
    
    # Verificar que exista al menos un registro en cotizaciones
    cursor.execute("SELECT id_cotizacion FROM cotizaciones LIMIT 1")
    cotizacion = cursor.fetchone()
    if not cotizacion:
        # Crear un registro en cotizaciones si no existe
        cursor.execute("INSERT INTO cotizaciones (tasa_cambio) VALUES (20.00)")
        connection.commit()
        cursor.execute("SELECT id_cotizacion FROM cotizaciones LIMIT 1")
        cotizacion = cursor.fetchone()
    
    tasa_cambio_id = cotizacion[0]
    
    try:
        cursor.execute("INSERT INTO pedidos (id_cliente, fecha_pedido, estado, total, tasa_cambio_id) VALUES (%s, NOW(), 'Pendiente', %s, %s)", (user_id, sum([item[2] for item in user_cart[user_id]]), tasa_cambio_id))
        order_id = cursor.lastrowid
        for item in user_cart[user_id]:
            cursor.execute("INSERT INTO detalle_pedido (id_pedido, id_producto, cantidad, precio_unitario) VALUES (%s, %s, %s, %s)", (order_id, item[0], 1, item[2]))
            cursor.execute("UPDATE productos SET disponible = disponible - 1 WHERE id_producto = %s", (item[0],))
        connection.commit()
        return order_id
    except mysql.connector.Error as err:
        if err.errno == 1062:
            print("Duplicate entry error. Resetting auto-increment sequence.")
            cursor.execute("SELECT MAX(id) FROM pedidos")
            max_id = cursor.fetchone()[0]
            cursor.execute(f"ALTER TABLE pedidos AUTO_INCREMENT = {max_id + 1}")
            connection.commit()
        else:
            print(f"An unexpected error occurred: {err}")
    finally:
        cursor.close()
        connection.close()

# Función para agregar más a la disponibilidad de sabores
def add_to_available_flavors(flavor_name, amount):
    connection = create_connection()
    if connection is None:
        return

    try:
        cursor = connection.cursor()
        update_query = """
        UPDATE sabores
        SET disponible = disponible + %s
        WHERE nombre = %s
        """
        cursor.execute(update_query, (amount, flavor_name))
        connection.commit()
        print(f"Se ha incrementado la cantidad disponible de {flavor_name} en {amount}.")
    except Error as e:
        print(f"Error al actualizar la cantidad disponible: {e}")
    finally:
        cursor.close()
        connection.close()

# Función para obtener horarios
def get_hours():
    hours = (
        "Nuestros horarios son:\n\n"
        "El horario del local del fuerte tiuna es:\n"
        "^ Lunes abrimos de 08:00 a 18:00\n"
        "^ Martes abrimos de 08:00 a 18:00\n"
        "^ Miércoles abrimos de 08:00 a 18:00\n"
        "^ Jueves abrimos de 08:00 a 18:00\n"
        "^ Viernes abrimos de 08:00 a 18:00\n"
        "^ Sábados Cerrado\n"
        "^ Domingos Cerrado\n\n"
        "El horario de la fábrica es:\n"
        "^ Lunes abrimos de 08:00 a 18:00\n"
        "^ Martes abrimos de 08:00 a 18:00\n"
        "^ Miércoles abrimos de 08:00 a 18:00\n"
        "^ Jueves abrimos de 08:00 a 18:00\n"
        "^ Viernes abrimos de 08:00 a 18:00\n"
        "^ Sábados abrimos de 08:00 a 12:00\n"
        "^ Domingos Cerrado\n\n"
        "El chatbot está disponible 24/7."
    )
    return hours

@bot.message_handler(commands=['help'])
def send_help(message):
    help_text = (
        "¡Hola! Soy el bot de Yoyo's Deli y estoy aquí para ayudarte con tus pedidos. Aquí tienes algunas instrucciones sobre cómo puedes usarme:\n\n"
        "Opciones disponibles:\n"
        "- *Dirección*: Pregunta por nuestras direcciones, por ejemplo, '¿Cuál es su dirección?'.\n"
        "- *Menú*: Pregunta por nuestro menú, por ejemplo, 'Muéstrame el menú'.\n"
        "- *Restaurante*: Puedes hacer un pedido para recoger en el restaurante, por ejemplo, 'Quiero apartar un pedido'.\n"
        "- *Delivery*: Puedes hacer un pedido para entrega a domicilio, por ejemplo, 'Quiero hacer un pedido a domicilio'.\n"
        "- *Eventos*: Pregunta por nuestros servicios para eventos, por ejemplo, 'Quiero hacer un pedido para un evento'.\n\n"
        "Palabras clave que entiendo:\n"
        "- 'hola', 'buenos días', 'buenas tardes', 'buenas noches', 'buenas'\n"
        "- 'dirección', 'direccion'\n"
        "- 'menú', 'menu'\n"
        "- 'restaurante'\n"
        "- 'delivery'\n"
        "- 'eventos'\n"
        "- 'apartar un pedido', 'reservar un pedido'\n"
        "- 'degustación', 'reunión', 'cumpleaños', 'boda', 'otro'\n\n"
        "Si tienes alguna otra pregunta o necesitas más información, ¡no dudes en preguntarme!"
    )
    bot.reply_to(message, help_text, parse_mode='Markdown')

# Mensaje de bienvenida
@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_state[message.chat.id] = "main_menu"
    bot.reply_to(message, "Hola, soy el bot de Yoyo's Deli. Esta es la información que te puedo ofrecer:\n\n"
                          "Nuestra dirección\n"
                          "Delivery\n"
                          "Instagram\n"
                          "Horarios\n"
                          "Menú\n"
                          "Eventos\n"
                          "¿En qué puedo ayudarte?")

# Función para obtener la lista de productos disponibles
def get_available_products():
    connection = create_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT id_producto, LOWER(TRIM(nombre)), precio FROM productos WHERE disponible > 0")
    products = cursor.fetchall()
    cursor.close()
    connection.close()
    print(f"Productos disponibles: {products}")  # Mensaje de depuración
    return {product[1]: (product[0], product[2]) for product in products}

# Función para identificar productos en el mensaje del usuario
def identify_products(message, available_products):
    identified_products = []
    message = message.lower().strip()
    for product_name in available_products:
        if product_name in message:
            identified_products.append(product_name)
    print(f"Productos identificados en el mensaje: {identified_products}")  # Mensaje de depuración
    return identified_products

# Función para manejo de preguntas frecuentes
def handle_faq(message):
    text = message.text.lower().strip()
    faq_responses = {
        "tiempo de entrega estimado": "El tiempo de entrega estimado es de 40 minutos. ¿Puedo ayudarte con algo más?",
        "pedido para llevar": "Sí, indíqueme si es pick up o delivery. ¿Puedo ayudarte con algo más?",
        "hacer un pedido en línea": "Puede escribirme para apartar su pedido. ¿Puedo ayudarte con algo más?",
        "opciones de pago disponibles": "Las opciones de pago disponibles son transferencias, PagoMóvil y efectivo (Dólares/Bolívares). ¿Puedo ayudarte con algo más?",
        "pedido para más tarde": "Sí, puede hacer un pedido para más tarde. ¿Puedo ayudarte con algo más?",
        "opciones vegetarianas": "Sí, las opciones serían capresa, zuliano y el light. ¿Puedo ayudarte con algo más?",
        "opciones sin gluten": "No disponemos de opciones sin gluten por los momentos. ¿Puedo ayudarte con algo más?",
        "modificar mi pedido": "Sí, puede modificar su pedido después de haberlo realizado. ¿Puedo ayudarte con algo más?",
        "rastrear mi pedido": "Le proporcionaré el número telefónico del repartidor. ¿Puedo ayudarte con algo más?",
        "cancelar mi pedido": "Sí, puede cancelarlo antes de pasar 10 minutos. ¿Puedo ayudarte con algo más?",
        "ofertas o promociones": "Tenemos una bandeja surtida de mini tequeños y mini pastelitos + salsa. ¿Puedo ayudarte con algo más?",
        "cantidad trae esa promoción": "La promoción incluye 18 mini tequeños, 13 mini tequeños yoyos y 20 mini pastelitos surtidos con salsa a elección, a un precio de 25 dólares. ¿Puedo ayudarte con algo más?",
        "menú personalizado": "Sí, indíqueme cómo quisiera personalizar su pedido. ¿Puedo ayudarte con algo más?",
        "cantidad mínima para un pedido": "La cantidad mínima para un pedido es a partir de una bandeja de tequeños o pastelitos. ¿Puedo ayudarte con algo más?",
        "entregas a domicilio": "Sí, desea hacer un pedido por delivery? ¿Puedo ayudarte con algo más?",
        "ubicado el restaurante": "El restaurante está ubicado en el parque cultural Tiuna el Fuerte, Longaray el Valle, Caracas. ¿Puedo ayudarte con algo más?",
        "horario de atención": "El horario de atención es de 12:30 pm a 7 pm de lunes a viernes. La fábrica atiende de 9 am a 5 pm de lunes a viernes. ¿Puedo ayudarte con algo más?",
        "reserva para cenar": "No es necesario hacer una reserva, puede ir cuando quiera en el horario establecido. ¿Puedo ayudarte con algo más?",
        "restaurante tiene estacionamiento": "Lamentablemente, el restaurante no dispone de estacionamiento. ¿Puedo ayudarte con algo más?",
        "comodidades para personas con discapacidad": "No, el restaurante no cuenta con acceso para sillas de ruedas. ¿Puedo ayudarte con algo más?",
        "ofrece Wi-Fi gratuito": "No disponemos de Wi-Fi. ¿Puedo ayudarte con algo más?",
        "área de juegos para niños": "Sí, el parque del mismo centro cultural en donde se encuentra nuestro local tiene un área de juegos para niños. ¿Puedo ayudarte con algo más?",
        "permite mascotas": "Sí, ya que el centro cultural dispone de mucho espacio. ¿Puedo ayudarte con algo más?",
        "servicio de catering": "Sí, disponemos de dicho servicio. ¿Puedo ayudarte con algo más?",
        "área para fumadores": "Sí, ya que el centro cultural dispone de mucho espacio y así no puede molestar a los demás clientes. ¿Puedo ayudarte con algo más?",
        "servicios de catering para eventos": "Sí, ofrecemos alquiler de stand para freir tequeños y pastelitos en el evento. ¿Puedo ayudarte con algo más?",
        "reservar el restaurante para un evento privado": "Lamentablemente, no ofrecemos reservas para eventos privados. ¡Te esperamos en nuestro horario habitual! ¿Puedo ayudarte con algo más?",
        "capacidad máxima para eventos": "No contamos con un espacio específico para eventos, por lo que no tenemos capacidad máxima definida. ¿Puedo ayudarte con algo más?",
        "menú personalizado para eventos": "No ofrecemos menús personalizados para eventos, pero nuestro menú regular tiene muchas opciones deliciosas. ¿Puedo ayudarte con algo más?",
        "restricciones dietéticas para eventos": "No ofrecemos opciones personalizadas para restricciones dietéticas en eventos, pero nuestro menú tiene algunas opciones que podrían adaptarse. ¿Puedo ayudarte con algo más?",
        "decoración para eventos": "No ofrecemos servicios de decoración, pero nuestro local tiene un ambiente acogedor y único. ¿Puedo ayudarte con algo más?",
        "música en vivo o DJ para eventos": "No contamos con música en vivo o DJ para eventos, pero nuestro ambiente es ideal para disfrutar de una agradable velada. ¿Puedo ayudarte con algo más?",
        "barra libre para eventos": "No ofrecemos barra libre para eventos, pero tenemos una selección de bebidas que puedes disfrutar. ¿Puedo ayudarte con algo más?",
        "opciones de estacionamiento para eventos": "No tenemos estacionamiento propio, pero hay opciones públicas cerca. ¿Puedo ayudarte con algo más?",
        "opciones de alojamiento para eventos": "No ofrecemos alojamiento, pero estamos en una zona céntrica con hoteles cercanos. ¿Puedo ayudarte con algo más?",
        "opciones de transporte para eventos": "No ofrecemos transporte, pero estamos en una zona de fácil acceso. ¿Puedo ayudarte con algo más?",
        "opciones de seguridad para eventos": "No ofrecemos seguridad específica para eventos, pero nuestro local está en una zona segura. ¿Puedo ayudarte con algo más?",
        "opciones de entretenimiento para eventos": "No ofrecemos entretenimiento para eventos, pero nuestro ambiente es ideal para disfrutar con amigos o familia. ¿Puedo ayudarte con algo más?",
        "opciones de iluminación para eventos": "No ofrecemos iluminación especial, pero nuestro local tiene una iluminación cálida y acogedora. ¿Puedo ayudarte con algo más?",
        "opciones de sonido para eventos": "No ofrecemos servicios de sonido, pero nuestro ambiente es perfecto para una conversación tranquila. ¿Puedo ayudarte con algo más?",
        "opciones de fotografía y videografía para eventos": "No ofrecemos fotografía o videografía, pero nuestro local es ideal para tomar fotos y crear recuerdos. ¿Puedo ayudarte con algo más?",
        "opciones de planificación de eventos": "No ofrecemos planificación de eventos, pero nuestro equipo está listo para ayudarte con tu visita. ¿Puedo ayudarte con algo más?",
        "opciones de limpieza post-evento": "No ofrecemos limpieza post-evento, pero nuestro local siempre está impecable. ¿Puedo ayudarte con algo más?",
        "menú temático para eventos": "No ofrecemos menús temáticos, pero nuestro menú regular tiene una gran variedad de opciones. ¿Puedo ayudarte con algo más?",
        "menú internacional para eventos": "No ofrecemos menús internacionales, pero nuestro menú tiene sabores únicos que seguro te encantarán. ¿Puedo ayudarte con algo más?",
    }

    for keyword, response in faq_responses.items():
        if keyword in text:
            bot.reply_to(message, response)
            user_state[message.chat.id] = "finalizar_conversacion"
            finalizar_conversacion(message)
            return True

    return False

# Función para finalizar la conversación
def finalizar_conversacion(message):
    bot.reply_to(message, "¿Puedo ayudarte con algo más?\n\n"
                          "Opciones disponibles:\n"
                          "- Dirección\n"
                          "- Delivery\n"
                          "- Instagram\n"
                          "- Horarios\n"
                          "- Menú\n"
                          "- Eventos\n"
                          "Por favor, elija una opción o diga 'no gracias' para finalizar la conversación.")
    user_state[message.chat.id] = "consulta_final"

@bot.message_handler(func=lambda message: user_state.get(message.chat.id) in ["get_name", "get_email", "get_address"])
def handle_user_info(message):
    user_id = message.chat.id
    text = message.text.strip()

    state = user_state[user_id]

    if state == "get_name":
        user_info[user_id] = {"name": text}
        bot.reply_to(message, "Por favor proporcione su dirección de correo electrónico.")
        user_state[user_id] = "get_email"
    elif state == "get_email":
        user_info[user_id]["email"] = text
        if user_state[user_id] == "delivery_order":
            bot.reply_to(message, "Por favor proporcione su dirección de entrega.")
            user_state[user_id] = "get_address"
        else:
            user_info[user_id]["address"] = None
            save_user_info_and_confirm_order(user_id, message)
    elif state == "get_address":
        user_info[user_id]["address"] = text
        save_user_info_and_confirm_order(user_id, message)

@bot.message_handler(func=lambda message: user_state.get(message.chat.id) == "choose_payment_method")
def handle_payment_method(message):
    user_id = message.chat.id
    text = message.text.lower().strip()

    if "pagomóvil" in text or "pago movil" in text:
        total_price = sum([item[2] for item in user_cart[user_id]])
        bot.reply_to(message, f"Por favor realice el pago mediante PagoMóvil:\n"
                              f"Banco: {PAGOMOVIL_BANCO}\n"
                              f"Cédula: {PAGOMOVIL_CEDULA}\n"
                              f"Teléfono: {PAGOMOVIL_TELEFONO}\n"
                              f"Precio total: ${total_price}, {total_price * 20} Bolívares.\n"
                              f"Envíe el comprobante de pago al número +58-424-884-23-96.")
        user_state[user_id] = "await_payment"
    elif "efectivo" in text:
        bot.reply_to(message, "Su pedido ha sido guardado. Por favor pase a retirarlo y pague en efectivo en el local.")
        request_user_info(user_id, message)
    else:
        bot.reply_to(message, "Por favor responda con 'PagoMóvil' o 'Efectivo'.")

def request_user_info(user_id, message):
    bot.reply_to(message, "Por favor proporcione su nombre y apellido.")
    user_state[user_id] = "get_name"

def save_user_info_and_confirm_order(user_id, message):
    connection = create_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("UPDATE clientes SET nombres=%s, direccion=%s, correo_electronico=%s WHERE id_cliente=%s",
                       (user_info[user_id]["name"], user_info[user_id]["address"], user_info[user_id]["email"], user_id))
        connection.commit()

        order_id = save_order(user_id)
        ordered_products = ', '.join([item[1] for item in user_cart[user_id]])
        total_price = sum([item[2] for item in user_cart[user_id]])
        bot.reply_to(message, f"Gracias por su pedido. Su número de cliente es {user_id} y su número de pedido es {order_id}.\n"
                              f"Detalles del pedido:\n{ordered_products}\n"
                              f"Precio total: ${total_price}")
        user_state[user_id] = "main_menu"
        user_cart[user_id] = []
        finalizar_conversacion(message)
    except mysql.connector.Error as err:
        print(f"Error al actualizar la información del cliente: {err}")
    finally:
        cursor.close()
        connection.close()

# Manejo de mensajes de texto con palabras clave
@bot.message_handler(func=lambda message: True)
def handle_message(message):
    user_id = message.chat.id
    text = message.text.lower().strip()

    if user_id not in user_state:
        user_state[user_id] = "main_menu"

    state = user_state[user_id]

    # Detectar saludos y mostrar el menú principal
    if any(greeting in text for greeting in ["hola", "buenos dias", "buenas tardes", "buenas noches", "buenas"]):
        bot.reply_to(message, "Hola, soy el bot de Yoyo's Deli. Esta es la información que te puedo ofrecer:\n\n"
                              "Nuestra dirección\n"
                              "Delivery\n"
                              "Instagram\n"
                              "Horarios\n"
                              "Menú\n"
                              "Eventos\n"
                              "¿En qué puedo ayudarte?")
        user_state[user_id] = "main_menu"
        return

    # Detectar preguntas sobre la dirección
    if "dirección" in text or "direccion" in text:
        bot.reply_to(message, "Aquí están nuestras direcciones:\n\n"
                              "Dirección del local:\n"
                              "Parque cultural Tiuna el Fuerte, Longaray el Valle, Caracas.\n\n"
                              "Dirección de la fábrica:\n"
                              "Calle Agustín Codazzi, Qta Noelisa, PB, Urb. Santa Mónica, Caracas, Miranda.")
        user_state[user_id] = "main_menu"
        finalizar_conversacion(message)
        return

    if "menu" in text or "menú" in text:
        bot.reply_to(message, get_combined_menu())
        user_state[user_id] = "main_menu"
        finalizar_conversacion(message)
        return

    if "horarios" in text or "horario" in text:
        bot.reply_to(message, get_hours())
        user_state[user_id] = "main_menu"
        finalizar_conversacion(message)
        return

    # Activar flujo de pedido para recoger en el restaurante
    if "apartar un pedido" in text or "reservar un pedido" in text:
        user_state[user_id] = "restaurant_order"
        bot.reply_to(message, "¿Desea hacer un pedido para recoger en el restaurante?")
        return

    if state == "main_menu":
        if "restaurante" in text:
            user_state[user_id] = "restaurant_order"
            bot.reply_to(message, "¿Desea hacer un pedido para recoger en el restaurante?")
        elif "eventos" in text:
            user_state[user_id] = "eventos"
            bot.reply_to(message, "¿Desea información sobre productos o promociones?")
        elif "horario" in text or "condiciones" in text:
            bot.reply_to(message, get_hours())
            user_state[user_id] = "main_menu"
            finalizar_conversacion(message)
        elif "delivery" in text:
            user_state[user_id] = "delivery"
            bot.reply_to(message, "Sí, tenemos delivery. ¿Desea hacer un pedido?")
        else:
            if not handle_faq(message):
                bot.reply_to(message, "Lo siento, no entendí su requerimiento. Por favor elija una opción válida:\n"
                                      "1. Restaurante\n"
                                      "2. Eventos\n"
                                      "3. Horario de atención y condiciones\n"
                                      "4. Delivery")

    elif state == "delivery":
        if "sí" in text or "si" in text:
            bot.reply_to(message, get_combined_menu())
            user_state[user_id] = "delivery_order"
            user_cart[user_id] = []
        else:
            bot.reply_to(message, "¿En qué más puedo ayudarte?\n\n"
                                  "Nuestra dirección\n"
                                  "Delivery\n"
                                  "Instagram\n"
                                  "Horarios\n"
                                  "Menú")
            user_state[user_id] = "main_menu"

    elif state == "delivery_order":
        # Obtener productos disponibles
        available_products = get_available_products()
        print(f"Texto del usuario: {text}")  # Mensaje de depuración
        print(f"Productos disponibles: {available_products}")  # Mensaje de depuración
        # Identificar productos solicitados en el mensaje del usuario
        products_requested = identify_products(text, available_products)
        print(f"Productos solicitados: {products_requested}")  # Mensaje de depuración
        unavailable_items = []
        for product_name in products_requested:
            if product_name in available_products:
                product_id, price = available_products[product_name]
                user_cart[user_id].append((product_id, product_name, price))
            else:
                unavailable_items.append(product_name)

        if unavailable_items:
            bot.reply_to(message, f"Los siguientes productos no están disponibles: {', '.join(unavailable_items)}. "
                                  "Por favor elija otros productos.")
            user_state[user_id] = "delivery_order"
        else:
            # Calcular el precio total
            total_price = sum([item[2] for item in user_cart[user_id]])
            # Listar productos ordenados
            ordered_products = ', '.join([item[1] for item in user_cart[user_id]])
            # Mensaje de depuración
            print(f"Carrito del usuario: {user_cart[user_id]}")
            print(f"Precio total: ${total_price}")
            bot.reply_to(message, f"Su pedido es:\n{ordered_products}\n"
                                  f"Precio total: ${total_price}\n¿Está seguro de que es su pedido?")
            user_state[user_id] = "confirm_order"

    elif state == "confirm_order":
        if "sí" in text or "si" in text:
            bot.reply_to(message, "¿Cómo desea pagar? Responda con 'PagoMóvil' o 'Efectivo'.")
            user_state[user_id] = "choose_payment_method"
        else:
            bot.reply_to(message, "¿En qué más puedo ayudarte?\n\n"
                                  "Nuestra dirección\n"
                                  "Delivery\n"
                                  "Redes sociales\n"
                                  "Horarios\n"
                                  "Eventos\n"
                                  "Menú")
            user_state[user_id] = "main_menu"

    elif state == "choose_payment_method":
        if "pagomóvil" in text or "pago movil" in text:
            total_price = sum([item[2] for item in user_cart[user_id]])
            bot.reply_to(message, f"Por favor realice el pago mediante PagoMóvil:\n"
                                  f"Banco: {PAGOMOVIL_BANCO}\n"
                                  f"Cédula: {PAGOMOVIL_CEDULA}\n"
                                  f"Teléfono: {PAGOMOVIL_TELEFONO}\n"
                                  f"Precio total: ${total_price}, {total_price * 20} Bolívares.\n"
                                  f"Envíe el comprobante de pago al número +58-424-884-23-96.")
            user_state[user_id] = "await_payment"
        elif "efectivo" in text:
            bot.reply_to(message, "Su pedido ha sido guardado. Por favor pase a retirarlo y pague en efectivo en el local.")
            request_user_info(user_id, message)
        else:
            bot.reply_to(message, "Por favor responda con 'PagoMóvil' o 'Efectivo'.")

    elif state == "await_payment":
        bot.reply_to(message, "Gracias por su pago. Lo confirmaremos y procederemos a guardar su pedido.")
        request_user_info(user_id, message)

    # Manejo de pedidos para recoger en el restaurante
    elif state == "restaurant_order":
        if "sí" in text or "si" in text:
            bot.reply_to(message, get_combined_menu())
            user_state[user_id] = "restaurant_order_confirm"
            user_cart[user_id] = []
        else:
            bot.reply_to(message, "¿En qué más puedo ayudarte?\n\n"
                                  "Nuestra dirección\n"
                                  "Delivery\n"
                                  "Instagram\n"
                                  "Horarios\n"
                                  "Menú")
            user_state[user_id] = "main_menu"

    elif state == "restaurant_order_confirm":
        # Obtener productos disponibles
        available_products = get_available_products()
        print(f"Texto del usuario: {text}")  # Mensaje de depuración
        print(f"Productos disponibles: {available_products}")  # Mensaje de depuración
        # Identificar productos solicitados en el mensaje del usuario
        products_requested = identify_products(text, available_products)
        print(f"Productos solicitados: {products_requested}")  # Mensaje de depuración
        unavailable_items = []
        for product_name in products_requested:
            if product_name in available_products:
                product_id, price = available_products[product_name]
                user_cart[user_id].append((product_id, product_name, price))
            else:
                unavailable_items.append(product_name)

        if unavailable_items:
            bot.reply_to(message, f"Los siguientes productos no están disponibles: {', '.join(unavailable_items)}. "
                                  "Por favor elija otros productos.")
            user_state[user_id] = "restaurant_order_confirm"
        else:
            # Calcular el precio total
            total_price = sum([item[2] for item in user_cart[user_id]])
            # Listar productos ordenados
            ordered_products = ', '.join([item[1] for item in user_cart[user_id]])
            # Mensaje de depuración
            print(f"Carrito del usuario: {user_cart[user_id]}")
            print(f"Precio total: ${total_price}")
            bot.reply_to(message, f"Su pedido es:\n{ordered_products}\n"
                                  f"Precio total: ${total_price}\n¿Está seguro de que es su pedido?")
            user_state[user_id] = "confirm_restaurant_order"

    elif state == "confirm_restaurant_order":
        if "sí" in text or "si" in text:
            bot.reply_to(message, "¿Cómo desea pagar? Responda con 'PagoMóvil' o 'Efectivo'.")
            user_state[user_id] = "choose_payment_method_restaurant"
        else:
            bot.reply_to(message, "¿En qué más puedo ayudarte?\n\n"
                                  "Nuestra dirección\n"
                                  "Delivery\n"
                                  "Redes sociales\n"
                                  "Horarios\n"
                                  "Eventos\n"
                                  "Menú")
            user_state[user_id] = "main_menu"

    elif state == "choose_payment_method_restaurant":
        if "pagomóvil" in text or "pago movil" in text:
            total_price = sum([item[2] for item in user_cart[user_id]])
            bot.reply_to(message, f"Por favor realice el pago mediante PagoMóvil:\n"
                                  f"Banco: {PAGOMOVIL_BANCO}\n"
                                  f"Cédula: {PAGOMOVIL_CEDULA}\n"
                                  f"Teléfono: {PAGOMOVIL_TELEFONO}\n"
                                  f"Precio total: ${total_price}, {total_price * 20} Bolívares.\n"
                                  f"Envíe el comprobante de pago al número +58-424-884-23-96.")
            user_state[user_id] = "await_payment_restaurant"
        elif "efectivo" in text:
            bot.reply_to(message, "Su pedido ha sido guardado. Por favor pase a retirarlo y pague en efectivo en el local.")
            request_user_info(user_id, message)
        else:
            bot.reply_to(message, "Por favor responda con 'PagoMóvil' o 'Efectivo'.")

    elif state == "await_payment_restaurant":
        bot.reply_to(message, "Gracias por su pago. Lo confirmaremos y procederemos a guardar su pedido.")
        request_user_info(user_id, message)

    # Manejo de pedidos para eventos
    elif state == "eventos":
        bot.reply_to(message, "Ofrecemos los siguientes servicios para eventos:\n"
                              "- Degustación: Incluye 10 cajas de mini tequeños o mini pastelitos.\n"
                              "- Reuniones: Puede ser para cumpleaños, bodas y otros tipos de reuniones.\n"
                              "¿Qué tipo de evento está planeando? Responda con 'Degustación' o 'Reunión'.")
        user_state[user_id] = "evento_tipo"

    elif state == "evento_tipo":
        if "degustación" in text or "degustacion" in text:
            bot.reply_to(message, "¿Desea realizar un pedido de productos para degustación?")
            user_state[user_id] = "evento_pedido"
        elif "reunión" in text or "reunion" in text:
            bot.reply_to(message, "¿Es para un cumpleaños, boda u otro tipo de reunión?")
            user_state[user_id] = "evento_reunion"
        else:
            bot.reply_to(message, "Por favor responda con 'Degustación' o 'Reunión'.")

    elif state == "evento_reunion":
        if "cumpleaños" in text or "boda" in text or "otro" in text:
            bot.reply_to(message, "¿Desea realizar un pedido de productos?")
            user_state[user_id] = "evento_pedido"
        else:
            bot.reply_to(message, "¿Es para un cumpleaños, boda u otro tipo de reunión?")

    elif state == "evento_pedido":
        if "sí" in text or "si" in text:
            bot.reply_to(message, get_combined_menu())
            user_state[user_id] = "evento_pedido_confirm"
            user_cart[user_id] = []
        else:
            bot.reply_to(message, "¿Desea alquilar un stand para su evento?")
            user_state[user_id] = "evento_stand"

    elif state == "evento_pedido_confirm":
        # Obtener productos disponibles
        available_products = get_available_products()
        print(f"Texto del usuario: {text}")  # Mensaje de depuración
        print(f"Productos disponibles: {available_products}")  # Mensaje de depuración
        # Identificar productos solicitados en el mensaje del usuario
        products_requested = identify_products(text, available_products)
        print(f"Productos solicitados: {products_requested}")  # Mensaje de depuración
        unavailable_items = []
        for product_name in products_requested:
            if product_name in available_products:
                product_id, price = available_products[product_name]
                user_cart[user_id].append((product_id, product_name, price))
            else:
                unavailable_items.append(product_name)

        if unavailable_items:
            bot.reply_to(message, f"Los siguientes productos no están disponibles: {', '.join(unavailable_items)}. "
                                  "Por favor elija otros productos.")
            user_state[user_id] = "evento_pedido_confirm"
        else:
            # Calcular el precio total
            total_price = sum([item[2] for item in user_cart[user_id]])
            # Listar productos ordenados
            ordered_products = ', '.join([item[1] for item in user_cart[user_id]])
            # Mensaje de depuración
            print(f"Carrito del usuario: {user_cart[user_id]}")
            print(f"Precio total: ${total_price}")
            bot.reply_to(message, f"Su pedido es:\n{ordered_products}\n"
                                  f"Precio total: ${total_price}\n¿Está seguro de que es su pedido?")
            user_state[user_id] = "confirm_evento_pedido"
        
    elif state == "confirm_evento_pedido":
        if "sí" in text or "si" in text:
            bot.reply_to(message, "¿Desea alquilar un stand para su evento?")
            user_state[user_id] = "evento_stand_option"
        else:
            request_user_info(user_id, message)
    
    elif state == "evento_stand_option":
        if "sí" in text or "si" in text:
           bot.reply_to(message, "Por favor proporcione la fecha y lugar del evento para el alquiler del stand.")
           user_state[user_id] = "evento_stand_details"
        else:
           bot.reply_to(message, "¿Cómo desea pagar? Responda con 'PagoMóvil' o 'Efectivo'.")
           user_state[user_id] = "choose_evento_payment"
    
    elif state == "evento_stand_details":
        user_info[user_id] = {"stand_details": text}
        bot.reply_to(message, "Gracias. Su solicitud de stand ha sido registrada.")
        bot.reply_to(message, "¿Cómo desea pagar? Responda con 'PagoMóvil' o 'Efectivo'.")
        user_state[user_id] = "choose_evento_payment"       
    
    elif state == "choose_evento_payment":
        if "pagomóvil" in text or "pago movil" in text:
            total_price = sum([item[2] for item in user_cart[user_id]])
            bot.reply_to(message, f"Por favor realice el pago mediante PagoMóvil:\n"
                                f"Banco: {PAGOMOVIL_BANCO}\n"
                                f"Cédula: {PAGOMOVIL_CEDULA}\n"
                                f"Teléfono: {PAGOMOVIL_TELEFONO}\n"
                                f"Precio total: ${total_price}, {total_price * 20} Bolívares.\n"
                                f"Envíe el comprobante de pago al número +58-424-884-23-96.")
            user_state[user_id] = "await_evento_payment"
        elif "efectivo" in text:
            bot.reply_to(message, "Su pedido ha sido guardado. Por favor pase a retirarlo y pague en efectivo en el local.")
            request_user_info(user_id, message)
        else:
            bot.reply_to(message, "Por favor responda con 'PagoMóvil' o 'Efectivo'.")
    
    elif state == "await_evento_payment":
        bot.reply_to(message, "Gracias por su pago. Lo confirmaremos y procederemos a guardar su pedido.")
        request_user_info(user_id, message)
    
    elif state == "consulta_final":
        if "no gracias" in text or "no" in text:
            bot.reply_to(message, "Gracias por usar nuestro servicio. ¡Hasta luego!")
            user_state[user_id] = "main_menu"
        elif "delivery" in text:
            user_state[user_id] = "delivery"
            bot.reply_to(message, "Sí, tenemos delivery. ¿Desea hacer un pedido?")
        elif "dirección" in text or "direccion" in text:
            bot.reply_to(message, "Aquí están nuestras direcciones:\n\n"
                                "Dirección del local:\n"
                                "Parque cultural Tiuna el Fuerte, Longaray el Valle, Caracas.\n\n"
                                "Dirección de la fábrica:\n"
                                "Calle Agustín Codazzi, Qta Noelisa, PB, Urb. Santa Mónica, Caracas, Miranda.")
            user_state[user_id] = "main_menu"
            finalizar_conversacion(message)
        elif "menú" in text or "menu" in text:
            bot.reply_to(message, get_combined_menu())
            user_state[user_id] = "main_menu"
            finalizar_conversacion(message)
        elif "horarios" in text or "horario" in text:
            bot.reply_to(message, get_hours())
            user_state[user_id] = "main_menu"
            finalizar_conversacion(message)
        else:
            bot.reply_to(message, "Por favor elija una opción válida o diga 'no gracias' para finalizar la conversación.")
            user_state[user_id] = "consulta_final"

# Iniciar el bot
def run_bot():
    while True:
        try:
            bot.polling(interval=1, timeout=60)  # Aumentar el timeout
        except requests.exceptions.ReadTimeout:
            print("Read Timeout occurred. Retrying in 5 seconds...")
            time.sleep(5)
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
            time.sleep(5)

if __name__ == "__main__":
    run_bot()
