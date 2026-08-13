# Dispatcher AI Arxitekturasi

Dispatcher AI tizimi chekka qurilmalar (Edge AI), backend API va frontend dashboard'dan iborat markazlashgan va on-premise (kon ichida) ishlovchi tizimdir.

## 1. Asosiy Modullar
- **Modul 01: Tarozi (Weighbridge)** - RS-232/Modbus TCP orqali avtomobil tarozilaridan to'g'ridan-to'g'ri (inson ishtirokisiz) vaznni oladi.
- **Modul 02: AI Hajm Nazorati** - Ekskavatordagi Jetson Orin Nano kamerasi orqali kovshlarni sanaydi.
- **Modul 03: GPS va Geofence** - Samosvallar harakatini GPS-tracker (TCP socket) orqali kuzatadi.
- **Control Loop (Nazorat Halqasi)** - AI hajmini va Tarozi og'irligini avtomatik solishtiradi. Nomuvofiqlik aniqlansa, Telegram orqali ogohlantiradi.

## 2. Texnologik Stek
- **Backend**: FastAPI (Python), PostgreSQL, Redis, SQLAlchemy.
- **Frontend**: Next.js, TailwindCSS, Recharts.
- **Edge AI**: NVIDIA Jetson, YOLOv8, MQTT (paho-mqtt).
- **Infratuzilma**: Docker & Docker Compose (On-premise deploy uchun tayyor).

## 3. Loyiha Tuzilmasi
```text
MineOS/
├── backend/          # FastAPI API, DB modellari, servislar
├── frontend/         # Next.js React ilovasi (Dashboard)
├── edge/             # Jetson Orin Nano (AI) uchun kodlar (YOLOv8 + MQTT)
├── data_simulation/  # Test/MVP uchun sintetik ma'lumot generatori
├── docs/             # Texnik hujjatlar (shu fayl)
└── docker-compose.yml# Ishlab chiqarish infratuzilmasi
```

## 4. Amalga Oshirish (3 Oylik MVP)
- **1-oy**: Tarozi integratsiyasi, Backend poydevori va GPS kuzatuvi.
- **2-oy**: AI Edge modeli va Control Loop (solishtirish) algoritmlari.
- **3-oy**: Frontend Dashboard, hisobotlar (Excel export), tizimni test qilish.
