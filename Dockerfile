# Use a base image that supports required tools (Python, Java, GDAL)
#FROM ubuntu:latest
FROM python:3.10

# Set environment variables for non-interactive installation
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y \ 
wget \
libgdal-dev \
 gdal-bin \
openjdk-21-jre \
osmctools \
osmium-tool \
nsis \
 #python3-gdal \
 && rm -rf /var/lib/apt/lists/*
# Install dependencies: Python3, pip, requests, Java (for mkgmap), GDAL (for ogr2ogr), and utility packages
#RUN apt-get update && \
#    apt-get install -y --no-install-recommends \
#    python3 \
#    python3-pip \
#    gdal-bin \
#    unzip \
#    wget \
#    tar && \

# Install Python requests library
COPY requirements.txt .
#RUN pip install --no-cache-dir gdal==$(gdal-config --version)
RUN pip install --no-cache-dir -r requirements.txt

# Setup application directory
WORKDIR /app

# --- MKGMAP SETUP ---
# Fetch the latest mkgmap snapshot (required for modern Garmin map features)
# https://www.mkgmap.org.uk/download/mkgmap-r4923.zip

ENV MKGMAP_VERSION "r4923" 
RUN wget -O /tmp/mkgmap.tar.gz "http://www.mkgmap.org.uk/download/mkgmap-${MKGMAP_VERSION}.tar.gz" && \
    tar -xzf /tmp/mkgmap.tar.gz -C /tmp && \
    mv /tmp/mkgmap-${MKGMAP_VERSION}/* /bin/ && \
    rm -rf /tmp/mkgmap-${MKGMAP_VERSION}

# Copy the Python script into the container
COPY run.py /app/run.py

# Create the data directory for input/output, which will be mounted by docker-compose
RUN mkdir -p /data

# Set entrypoint to run the Python script
#ENTRYPOINT ["python3", "/app/converter.py"]