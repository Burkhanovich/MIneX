# Dispatcher AI - Investor uchun QA (Questions & Answers)

**Savol: Bu tizim qanday qilib o'g'irlik va inson omilini kamaytiradi?**  
**Javob:** Tizim "Control Loop" (Nazorat Halqasi) arxitekturasida ishlaydi. Ekskavatorda ortilgan yuk hajmi (AI orqali) va tarozidan o'tgan yuk og'irligi (apparat darajasida) mustaqil tarzda o'lchanadi. Agar ekskavator 10 m³ yuk ortganini yozsa, lekin tarozidan 2 m³ yuk o'tsa (yoki umuman o'tmasa), tizim avtomatik tarzda "CHECK" statusini beradi va telegram orqali ogohlantiradi.

**Savol: Nega bulutli (Cloud) emas, balki On-Premise (mahalliy server) tanlangan?**  
**Javob:** Ko'mir konlari kabi chekka hududlarda internet aloqasi barqaror emas. On-Premise o'rnatish tizimning internetsiz ham ishlashini kafolatlaydi. Edge qurilmalari oflayn ma'lumotlarni buferlaydi va lokal tarmoq tiklanganda markaziy serverga yuboradi.

**Savol: 3 oylik muddat ichida amalga oshirish qanchalik real?**  
**Javob:** Biz tizimni modulli (microservices) arxitektura asosida qurdik va MVP (Minimum Viable Product) qamrovini qat'iy belgiladik.  
- Tarozilar Modbus/RS-232 kabi standart protokollardan foydalanadi (tayyor kutubxonalar bilan integratsiya qilinadi).
- AI deteksiyasi faqatgina kovshlarni sanashga (murakkab hajm modellashtirish o'rniga "count * avg_volume" formulasiga) asoslangan.
Bu esa loyihani 3 oyda topshirish xavfini keskin kamaytiradi.

**Savol: Tarozini manipulyatsiya qilish mumkinmi?**  
**Javob:** Tarozi ko'rsatkichlari faqat o'qish uchun (read-only) sensorlardan olinadi va ma'lumotlar bazasida "immutable" (o'zgarmas) qilib saqlanadi. Agar operator ma'lumotni qo'lda kiritsa, tizim bu yozuvga alohida `is_simulation` yoki `manual` belgisini qo'yadi. Asl apparat qiymatlari Audit Log'da abadiy saqlanadi.
