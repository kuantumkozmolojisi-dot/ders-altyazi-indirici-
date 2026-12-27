# Ders Altyazısı İndirici

Termux üzerinde çalışan, YouTube videolarından erişilebilir **Türkçe altyazıyı** alan Python aracı. Video dosyasını indirmez; yalnızca altyazı metnini çıkarır.

## Özellikler

- YouTube bağlantısını yapıştırıp Enter'a basınca videoyu hemen işler.
- Önce normal/yükleyici tarafından eklenmiş Türkçe altyazıyı tercih eder.
- Normal Türkçe altyazı yoksa otomatik Türkçe altyazısını dener.
- İngilizce veya başka dilde altyazı indirmez; alternatif dil izlerini birleştirmez.
- Aynı video ve bağlantının aynı oturumda tekrar işlenmesini önler.
- Altyazı metnini temizler, tekrar eden satırları ayıklar ve video başına klasörler.
- Birleşik metin, işlem raporu ve ZIP arşivi oluşturur.
- En güncel TXT, rapor ve ZIP dosyalarını Android'in İndirilenler ana klasörüne de kopyalar.
- Python standart kütüphanesi dışında ek Python paketi gerektirmez; altyazıyı almak için `yt-dlp` kullanır.

## Kurulum (Android / Termux)

Termux'u açıp şu komutları sırayla çalıştır:

```sh
pkg update
pkg install python python-yt-dlp -y
termux-setup-storage
```

`termux-setup-storage` komutundan sonra Android'in dosya erişimi iznini ver.

## Çalıştırma

Depodan `ders_altyazi_v2.py` dosyasını Termux'a indirip dosyanın bulunduğu klasöre geç. Ardından:

```sh
python ders_altyazi_v2.py
```

Program açılınca:

1. Bir YouTube video bağlantısını yapıştır ve Enter'a bas.
2. Başka ders videolarını da aynı şekilde sırayla ekle.
3. İşin bitince `Q` yazıp Enter'a bas.

Her video eklendiğinde çıktılar güncellenir.

## Dosyaların konumu

Çıktılar şu klasörde tutulur:

```text
~/storage/downloads/Ders_Altyazilari/
```

Her oturum için tarih-saat içeren ayrı bir klasör oluşturulur. En güncel şu dosyalar ayrıca doğrudan Android **İndirilenler** ana klasörüne kopyalanır:

- `TUM_ALTYAZILAR.txt`
- `RAPOR.txt`
- `DERS_ALTYAZILARI.zip`

## Bilinmesi gerekenler

- Video özel, kaldırılmış veya erişime kapalıysa altyazı alınamayabilir.
- Videoda erişilebilir Türkçe altyazı izi yoksa araç başka bir dile geçmez.
- Otomatik altyazılar konuşma tanıma hataları içerebilir. Önemli terimleri kaynak videoyla doğrula.
- Bu araç yalnızca erişimin olan ve indirmen/işlemen için gerekli haklara sahip olduğun içeriklerde kullanılmalıdır.

## Dosya

Ana program: [`ders_altyazi_v2.py`](./ders_altyazi_v2.py)
