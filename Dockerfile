
# Imagen base de Python 3.12
FROM python:3.12-slim

# Configuración de Python para Docker
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Directorio de trabajo
WORKDIR /app

# Dependencias del sistema y Supervisor
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgl1 \
    supervisor \
    && rm -rf /var/lib/apt/lists/*

# Copiar dependencias de Python
COPY requirements.txt .

# Instalar dependencias
RUN pip install --no-cache-dir -r requirements.txt

# Copiar código fuente y configuración de Supervisor
COPY . .
COPY docker/supervisord.conf /etc/supervisor/conf.d/parque-vehicular.conf

# Preparar los recursos públicos que WhiteNoise servirá con DEBUG desactivado.
RUN DJANGO_SECRET_KEY=static-build-key APP_DEBUG=false python manage.py collectstatic --noinput

# Puerto interno del servidor Django
EXPOSE 8000

# Ejecutar Gunicorn y notificaciones mediante Supervisor
CMD ["supervisord", "-n", "-c", "/etc/supervisor/conf.d/parque-vehicular.conf"]
