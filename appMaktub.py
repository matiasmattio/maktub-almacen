import streamlit as st
import pandas as pd
import pyodbc
import cv2
import av
from pyzbar.pyzbar import decode
from streamlit_webrtc import webrtc_streamer, VideoProcessorBase, RTCConfiguration

# 1. Configuración principal de la página
st.set_page_config(page_title="Maktub Almacen", page_icon="📦", layout="wide")

# --- Clase para procesar el video en vivo ---
class LectorBarras(VideoProcessorBase):
    def __init__(self):
        self.codigo_detectado = ""

    def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
        # Convertimos el cuadro de video a un formato que OpenCV entienda
        img = frame.to_ndarray(format="bgr24")
        
        # Buscamos códigos de barra en este cuadro
        codigos = decode(img)
        
        for codigo in codigos:
            self.codigo_detectado = codigo.data.decode('utf-8')
            
            # Dibujamos un rectángulo verde sobre el video para dar feedback visual
            (x, y, w, h) = codigo.rect
            cv2.rectangle(img, (x, y), (x + w, y + h), (0, 100, 0), 2)
            cv2.putText(img, self.codigo_detectado, (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 100, 0), 2)
            
        return av.VideoFrame.from_ndarray(img, format="bgr24")
# --------------------------------------------

# Inicializar el historial en la memoria de la sesión
if 'historial' not in st.session_state:
    st.session_state.historial = pd.DataFrame(columns=["Nombre del Producto", "Precio de Venta", "Tipo de Búsqueda"])

# --- NUEVO: Inicializar memoria para múltiples resultados ---
if 'resultados_multiples' not in st.session_state:
    st.session_state.resultados_multiples = []

st.title("📦 Maktub Almacen - Consulta de Precios")

# 2. Barra Lateral: Configuración de la base de datos SQL
st.sidebar.header("⚙️ Configuración SQL")
db_host = st.sidebar.text_input("Host de la BD", value="DESKTOP-8D1DUS4")
db_user = st.sidebar.text_input("Usuario", value="LaPrimavera")
db_pass = st.sidebar.text_input("Clave de acceso", value="asd159", type="password")
db_name = st.sidebar.text_input("Nombre de la Base de Datos", value="Supermercado")
db_port = st.sidebar.text_input("Puerto", value="1433")

# --- NUEVO: Botón para probar la conexión con SQL Server ---
if st.sidebar.button("🔌 Probar Conexión"):
    if not (db_user and db_name):
        st.sidebar.warning("⚠️ Ingresa el Usuario y el Nombre de la Base de Datos.")
    else:
        try:
            # Armamos la cadena de conexión para SQL Server
            # Usamos el driver genérico que viene en Windows por defecto
            conn_str = (
                r'DRIVER={SQL Server};'
                rf'SERVER={db_host},{db_port};'
                rf'DATABASE={db_name};'
                rf'UID={db_user};'
                rf'PWD={db_pass}'
            )
            
            # Intentamos conectarnos
            conexion_test = pyodbc.connect(conn_str)
            
            st.sidebar.success("✅ ¡Conexión exitosa a SQL Server!")
            conexion_test.close()
                
        except Exception as e:
            st.sidebar.error(f"❌ Error al conectar: {e}")
# -------------------------------------------

# 3. Área Principal: Opciones de búsqueda
st.subheader("Buscador de Productos")

col1, col2 = st.columns([1, 2])

with col1:
    criterio_busqueda = st.radio(
        "Seleccione el método de búsqueda:",
        ("Código de Barra", "Nombre del Producto", "Cámara"),
        index=2
    )

ejecutar_busqueda = False
valor_busqueda = ""

with col2:
    if criterio_busqueda in ["Código de Barra", "Nombre del Producto"]:
        valor_busqueda = st.text_input(f"Ingrese el {criterio_busqueda.lower()}:")
        if st.button("Consultar Producto", type="primary"):
            ejecutar_busqueda = True
            
    else:
        st.write("📹 Escáner en vivo activado. Apunta al código de barras.")
        
        # Iniciamos el transmisor de video
        ctx = webrtc_streamer(
            key="escaner-continuo",
            video_processor_factory=LectorBarras,
            media_stream_constraints={"video": True, "audio": False},
            rtc_configuration=RTCConfiguration(
                {"iceServers": [{"urls": ["stun:stun.l.google.com:19302"]}]}
            )
        )
        
        # Streamlit necesita que interactuemos para sincronizar el video con la base de datos
        if ctx.video_processor and ctx.video_processor.codigo_detectado:
            valor_busqueda = ctx.video_processor.codigo_detectado
            st.success(f"✅ Código detectado: {valor_busqueda}")
            
            # Este botón actúa como el "Bip" del escáner para confirmar la lectura
            if st.button(f"🔍 Consultar {valor_busqueda} en SQL Server", type="primary"):
                ejecutar_busqueda = True
                ctx.video_processor.codigo_detectado = "" # Limpiamos para el próximo producto

# Lógica de conexión a SQL Server (Se ejecuta si la bandera es True)
if ejecutar_busqueda:
    if not (db_user and db_name):
        st.warning("⚠️ Por favor, configure el Usuario y el Nombre de la base de datos en el panel lateral.")
    elif valor_busqueda:
        try:
            conn_str = (
                r'DRIVER={SQL Server};'
                rf'SERVER={db_host},{db_port};'
                rf'DATABASE={db_name};'
                rf'UID={db_user};'
                rf'PWD={db_pass}'
            )
            conexion = pyodbc.connect(conn_str)
            cursor = conexion.cursor()

            # La búsqueda en base de datos
            if criterio_busqueda in ["Código de Barra", "Cámara"]:
                query = "SELECT prodNombre, prodPrecioActual FROM IProducto WHERE prodCodigo = ?"
                cursor.execute(query, (valor_busqueda,))
            else:
                query = "SELECT prodNombre, prodPrecioActual FROM IProducto WHERE prodNombre LIKE ?"
                cursor.execute(query, (f"%{valor_busqueda}%",))
                
            # AHORA TRAEMOS TODOS LOS RESULTADOS
            resultados = cursor.fetchall()

            if len(resultados) == 0:
                st.error("❌ Producto no encontrado en la base de datos.")
                st.session_state.resultados_multiples = [] # Limpiamos memoria

            elif len(resultados) == 1:
                # CASO A: Un solo resultado exacto
                nombre_prod = resultados[0].prodNombre
                precio_prod = float(resultados[0].prodPrecioActual)

                st.success("✅ Producto encontrado en Maktub Almacen")
                st.metric(label=nombre_prod, value=f"${precio_prod:,.2f}")

                nuevo_registro = pd.DataFrame([{
                    "Nombre del Producto": nombre_prod,
                    "Precio de Venta": f"${precio_prod:,.2f}",
                    "Tipo de Búsqueda": criterio_busqueda
                }])
                st.session_state.historial = pd.concat([nuevo_registro, st.session_state.historial], ignore_index=True)
                st.session_state.resultados_multiples = [] # Limpiamos memoria
                
            else:
                # CASO B: Múltiples resultados
                # Guardamos los resultados en la memoria como diccionarios
                st.session_state.resultados_multiples = [{"nombre": r.prodNombre, "precio": float(r.prodPrecioActual)} for r in resultados]
                st.info(f"🔎 Se encontraron {len(resultados)} productos. Por favor, selecciona uno debajo.")

            cursor.close()
            conexion.close()

        except Exception as e:
            st.error(f"Ocurrió un error al consultar la base de datos: {e}")

        except Exception as e:
            st.error(f"Ocurrió un error al consultar la base de datos: {e}")

# --- NUEVA SECCIÓN: Selector para múltiples resultados ---
if len(st.session_state.resultados_multiples) > 0:
    st.divider()
    st.warning("⚠️ Hay varios productos que coinciden con tu búsqueda:")
    
    # Armamos un diccionario con el formato "Nombre - $Precio" para que sea fácil de leer
    opciones = {f"{p['nombre']} - ${p['precio']:,.2f}": p for p in st.session_state.resultados_multiples}
    
    # Menú desplegable para elegir
    producto_elegido = st.selectbox("Selecciona el producto correcto:", options=list(opciones.keys()))
    
    # Botón para confirmar la elección
    if st.button("✔️ Confirmar Selección", type="primary"):
        datos_prod = opciones[producto_elegido]
        nombre_prod = datos_prod['nombre']
        precio_prod = datos_prod['precio']
        
        st.success("✅ Producto confirmado")
        st.metric(label=nombre_prod, value=f"${precio_prod:,.2f}")
        
        nuevo_registro = pd.DataFrame([{
            "Nombre del Producto": nombre_prod,
            "Precio de Venta": f"${precio_prod:,.2f}",
            "Tipo de Búsqueda": "Nombre (Selección múltiple)"
        }])
        st.session_state.historial = pd.concat([nuevo_registro, st.session_state.historial], ignore_index=True)
        
        # Vaciamos la lista para que el selector desaparezca una vez confirmado
        st.session_state.resultados_multiples = []
        st.rerun() # Esto recarga la página suavemente para limpiar la pantalla
# --------------------------------------------------------

# 4. Grilla de los últimos productos consultados
st.divider()
st.subheader("📋 Últimos productos consultados")

if not st.session_state.historial.empty:
    # Mostramos el dataframe interactivo
    st.dataframe(st.session_state.historial, use_container_width=True, hide_index=True)
else:
    st.caption("Aún no se han realizado consultas en esta sesión.")