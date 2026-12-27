import os, json, requests, feedparser
from datetime import datetime

NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()
GORULEN_DOSYA = "gorulenler.json"
ILANLAR_DOSYA = "ilanlar.json"

PROFIL = {
    "puan_turu": "P93",
    "puan": 69,
    "bolum": "elektrik",
    "iller": ["kayseri", "istanbul", "ankara", "kocaeli"]
}

KAYNAKLAR = [
    ("Kariyer Kapisi", "https://www.kariyerkapisi.gov.tr/rss"),
    ("Kamu Ilanlari SBB", "https://kamuilan.sbb.gov.tr/rss"),
    ("Memurlar.net", "https://www.memurlar.net/rss/"),
    ("Isin Olsa", "https://www.isinolsa.com/rss/"),
]

def yukle(dosya, varsayilan):
    if os.path.exists(dosya):
        with open(dosya, "r", encoding="utf-8") as f:
            return json.load(f)
    return varsayilan

def kaydet(dosya, veri):
    with open(dosya, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)

def ntfy_gonder(baslik, mesaj):
    if not NTFY_KONU:
        print("NTFY_KONU bos, bildirim gonderilmedi.")
        return
    url = f"https://ntfy.sh/{NTFY_KONU}"
    try:
        requests.post(url, data=(baslik + "\n\n" + mesaj).encode("utf-8"), timeout=10)
        print("Bildirim gonderildi:", baslik)
    except Exception as e:
        print("Bildirim hatasi:", e)

def uygun_mu(metin):
    m = metin.lower()
    if PROFIL["bolum"] in m or "tekniker" in m or "memur" in m or "elektrik" in m:
        return True
    return False

def main():
    gorulen_liste = yukle(GORULEN_DOSYA, [])
    ilk_calisma = len(gorulen_liste) == 0
    gorulen = set(gorulen_liste)
    mevcut_ilanlar = yukle(ILANLAR_DOSYA, [])
    yeni_sayisi = 0

    for kaynak_adi, url in KAYNAKLAR:
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                print(f"{kaynak_adi}: HTTP {r.status_code}")
                continue
            feed = feedparser.parse(r.content)
            for giris in feed.entries[:30]:
                link = giris.get("link", "")
                baslik = giris.get("title", "")
                ozet = giris.get("summary", "")
                ilan_id = link or baslik
                if not ilan_id or ilan_id in gorulen:
                    continue
                gorulen.add(ilan_id)
                if uygun_mu(baslik + " " + ozet):
                    yeni_sayisi += 1
                    ilan = {
                        "id": ilan_id,
                        "baslik": baslik,
                        "kaynak": kaynak_adi,
                        "link": link,
                        "ozet": ozet[:300],
                        "tarih": datetime.now().isoformat()
                    }
                    mevcut_ilanlar.insert(0, ilan)
                    ntfy_gonder(f"Yeni Ilan: {kaynak_adi}", f"{baslik}\n{link}")
        except Exception as e:
            print(f"{kaynak_adi} hatasi: {e}")

    kaydet(GORULEN_DOSYA, list(gorulen))
    kaydet(ILANLAR_DOSYA, mevcut_ilanlar[:200])
    print(f"Tarama bitti. Yeni uygun ilan: {yeni_sayisi}")

    if ilk_calisma or yeni_sayisi == 0:
        ntfy_gonder("KamuEsle Robot", f"Tarama tamamlandi. Yeni uygun ilan: {yeni_sayisi}. Sistem aktif.")

if __name__ == "__main__":
    main()
