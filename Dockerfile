# Imagen base de Python 3.12
FROM python:3.12-slim

# Evitar archivos .pyc y habilitar registros en tiempo real
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Directorio de trabajo dentro del contenedor
WORKDIR /app

# Instalar dependencias del sistema para OpenCV
RUN apt-get update && apt-get install -y \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

# Copiar las dependencias de Python
COPY requirements.txt .

# Instalar las bibliotecas del proyecto
RUN pip install --no-cache-dir -r requirements.txt

# Copiar el código fuente
COPY . .

# Puerto de la aplicación Django
EXPOSE 8000

# Comando provisional para ejecutar Django en pruebas locales
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]