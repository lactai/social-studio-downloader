<div align="center">

# Social Studio

**Modern, hızlı ve gelişmiş YouTube, TikTok & Instagram Video / MP3 İndirici**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![yt-dlp](https://img.shields.io/badge/yt--dlp-Powered-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://github.com/yt-dlp/yt-dlp)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-Required-007808?style=for-the-badge&logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-7c5cff?style=for-the-badge)](LICENSE)

*Python + FastAPI + WebSocket + yt-dlp altyapısıyla çalışan, modern koyu cam (glassmorphism) masaüstü arayüzlü açık kaynak medya indirme stüdyosu.*

</div>

---

## Öne Çıkan Özellikler

- **YouTube, TikTok & Instagram Desteği:** Bağlantıyı yapıştırdığınız anda platformu otomatik tanır ve arayüzün ortam ışığını platform rengine göre uyarlar.
- **Yüksek Kaliteli Video & Ses İndirme:**
  - **Video:** `En İyi`, `4K (2160p)`, `2K (1440p)`, `1080p`, `720p`, `480p` — `MP4`, `MKV`, `WEBM`
  - **Ses:** `MP3`, `M4A`, `WAV`, `FLAC`, `OPUS` — `320 / 256 / 192 / 128 kbps`
- **Akıllı Medya Analizi & Playlist Seçici:** İndirmeden önce kapak resmi, süre, izlenme sayısı ve tahmini dosya boyutlarını gösterir; YouTube oynatma listelerinden istediğiniz videoları seçip tek tıkla sıraya eklemenizi sağlar.
- **Zaman Aralığı Kırpma (Clip Trimmer):** Videonun yalnızca belirttiğiniz saniye/dakika aralığını (örn. `00:30` – `01:45`) FFmpeg ile hassas şekilde keserek indirir.
- **Toplu İndirme & Eşzamanlı Kuyruk:** Birden fazla linki satır satır yapıştırıp aynı anda (1–5 arası ayarlanabilir) indirebilir; hız (`MB/s`), kalan süre (`ETA`) ve ilerleme çubuğunu WebSocket üzerinden canlı takip edebilirsiniz.
- **Akıllı İşleme:** Otomatik albüm kapağı (thumbnail) gömme, ID3/metadata yazma, `.srt` altyazı indirme/gömme ve YouTube **SponsorBlock** entegrasyonu.
- **Tarayıcı Çerezleri (Cookies):** Yaş sınırlı YouTube videoları veya giriş gerektiren Instagram içerikleri için Chrome, Edge, Firefox, Brave ve Opera çerez desteği.
- **Aranabilir İndirme Geçmişi:** SQLite tabanlı yerel geçmiş, platform filtresi, tek tıkla **Klasörde Göster** / **Dosyayı Aç** ve arayüzden tek tıkla `yt-dlp` güncelleme.
- **Masaüstü Uygulama Modu:** Windows'ta Edge/Chrome `--app` moduyla adres çubuğu olmadan şık bir masaüstü penceresi gibi açılır.

---

## Gereksinimler

- **Python 3.10 veya üzeri**
- **FFmpeg** (MP3 dönüşümü, 1080p/4K video+ses birleştirme, kırpma ve kapak gömme için gereklidir)

<details>
<summary>FFmpeg Kurulum Komutları (Windows / macOS / Linux)</summary>

- **Windows (WinGet):**
  ```powershell
  winget install Gyan.FFmpeg
  ```
- **macOS (Homebrew):**
  ```bash
  brew install ffmpeg
  ```
- **Ubuntu / Debian:**
  ```bash
  sudo apt update && sudo apt install ffmpeg
  ```

</details>

---

## Kurulum ve Çalıştırma

### 1. Repoyu Klonlayın
```bash
git clone https://github.com/lactai/social-studio-downloader.git
cd social-studio-downloader
```

### 2. Başlatın

- **Windows (Tek Tıkla):**
  `baslat.bat` dosyasına çift tıklayın. İlk çalıştırmada `.venv` sanal ortamını oluşturur, bağımlılıkları kurar ve uygulamayı açar.

- **macOS / Linux:**
  ```bash
  chmod +x start.sh
  ./start.sh
  ```

- **Manuel Çalıştırma:**
  ```bash
  python -m venv .venv
  # Windows: .venv\Scripts\activate
  # macOS/Linux: source .venv/bin/activate
  pip install -r requirements.txt
  python app.py
  ```

> **İpucu:** Yalnızca sunucuyu başlatıp tarayıcıyı kendiniz açmak isterseniz `python app.py --no-browser --port 8765` komutunu kullanabilirsiniz.

---

## Proje Yapısı

```text
├── app.py                  # FastAPI sunucusu, WebSocket hub ve masaüstü başlatıcı
├── downloader.py           # yt-dlp + FFmpeg çoklu indirme motoru ve kuyruk yöneticisi
├── database.py             # SQLite ayarlar ve indirme geçmişi katmanı
├── static/
│   ├── index.html          # Arayüz iskeleti
│   ├── styles.css          # Modern koyu cam (glassmorphism) tasarım
│   └── app.js              # WebSocket istemcisi ve etkileşimli ön yüz mantığı
├── baslat.bat              # Windows tek tıkla başlatıcı
├── start.sh                # macOS / Linux başlatıcı
├── requirements.txt        # Python bağımlılıkları
├── CONTRIBUTING.md         # Katkıda bulunma rehberi
└── LICENSE                 # MIT Lisansı
```

---

## Yasal Uyarı

Bu yazılım yalnızca **kişisel kullanım, eğitim ve telif hakkı sahibi olduğunuz / indirme izniniz bulunan içerikleri arşivleme** amacıyla geliştirilmiştir. İndirdiğiniz içeriklerin telif haklarına ve ilgili platformların kullanım koşullarına uymak tamamen kullanıcının sorumluluğundadır.

---

## Katkıda Bulunma & Lisans

Katkılarınız memnuniyetle karşılanır! Ayrıntılar için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına göz atabilirsiniz.

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır.
