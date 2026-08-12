# MineOS · ERP (Ko'mir koni uchun hajm-nazorat va boshqaruv platformasi)

## Loyiha Haqida
MineOS tizimi — bu ko'mir konida hajm nazoratini ta'minlovchi, ma'lumotlarni markazlashtiruvchi va inson omili / o'g'riliklarni kamaytiruvchi yechimdir. Ushbu platforma AI-Edge kameralari va Tarozi ma'lumotlarini o'zaro solishtirish (Control Loop) mexanizmi bilan ishlaydi.

## Texnologiyalar
* **Backend**: FastAPI, PostgreSQL, Redis, SQLAlchemy.
* **Frontend**: Next.js (React), TailwindCSS.
* **AI/Edge**: YOLOv8, NVIDIA Jetson, MQTT.
* **Deployment**: Docker, Docker Compose (On-Premise).

## O'rnatish (Qisqacha)
```bash
git clone https://github.com/Burkhanovich/MIneX.git
cd MIneX

# Muhit o'zgaruvchilarini sozlash
cp .env.example .env

# Docker orqali barcha servislarni ko'tarish
docker-compose up -d --build
```

## Arxitektura haqida
Tizim arxitekturasi bilan tanishish uchun `docs/architecture.md` va investorlar uchun mo'ljallangan `docs/investor_qa.md` fayllarini o'qing.
