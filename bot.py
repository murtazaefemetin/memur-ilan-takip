import os, json, requests, feedparser
from datetime import datetime

NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()
GORULEN_DOSYA = "gorulenler.json"
ILANLAR_DOSYA = "ilanlar.json"
DURUM_DOSYA = "durum.json"

KAYNAKLAR = [
    ("Kariyer Kapisi", "https://www.kariyerkapisi.gov.tr/rss"),
    ("Kamu Ilanlari SBB", "https://kamuilan.sbb.gov.tr/rss"),
    ("Memurlar.net", "https://www.memurlar.net/rss/"),
    ("Isin Olsa", "https://www.isinolsa.com/rss/"),
    ("Kamu Personel Alimi", "https://www.kamupersonelialimi.com/rss/"),
]

YASAKLI_KELIMELER = [
    "volkswagen", "otomobil", "araba", "araç", "model", "fiyat", "indirim",
    "kampanya", "test sürüşü", "ikinci el", "elektrikli araç", "şarj istasyonu",
    "zam", "vergi", "maaş zammı", "emekli maaşı", "burç", "hava durumu"
]

ILAN_KELIMELERI = [
    "alım", "alimi", "alımı", "personel", "memur", "sözleşmeli", "tekniker",
    "teknisyen", "kadro", "başvuru", "ilan", "kamu", "bakanlığı", "belediye",
    "üniversite", "işkur", "kpss", "atama", "yerleştirme", "mühendis", "işçi"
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

def birim_bul(metin):
    m = metin.lower()
    if "işkur" in m or "iskur" in m or "4/c" in m or "sürekli işçi" in m:
        return "İŞKUR / Kamu İşçi Alımları"
    if "belediye" in m or "yerel yönetim" in m or "il özel idaresi" in m:
        return "Belediyeler ve Yerel Yönetimler"
    if "üniversite" in m or "rektörlük" in m or "akademik" in m:
        return "Üniversiteler"
    if "msb" in m or "jandarma" in m or "sahil güvenlik" in m or "emniyet" in m or "askeri" in m or "subay" in m or "astsubay" in m:
        return "Askeri ve Güvenlik"
    if "sağlık" in m or "hastane" in m or "tabip" in m or "hemşire" in m:
        return "Sağlık Kuruluşları"
    if "kit" in m or "tcdd" in m or "botaş" in m or "tubitak" in m or "eüaş" in m or "ttk" in m:
        return "KİT ve Bağlı Ortaklıklar"
    return "Bakanlık ve Kamu Kurumları"

def ilan_uygun_mu(baslik, ozet):
    metin = (baslik + " " + ozet).lower()
    for y in YASAKLI_KELIMELER:
        if y in metin:
            return False
    if not any(k in metin for k in ILAN_KELIMELERI):
        return False
    return ("elektrik" in metin or "tekniker" in metin or "teknisyen" in metin or "memur" in metin or "personel" in metin or "kamu" in metin)

def main():
    gorulen_liste = yukle(GORULEN_DOSYA, [])
    ilk_calisma = len(gorulen_liste) == 0
    gorulen = set(gorulen_liste)
    mevcut_ilanlar = yukle(ILANLAR_DOSYA, [])
    yeni_sayisi = 0
    durumlar = []

    for kaynak_adi, url in KAYNAKLAR:
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                durumlar.append({"ad": kaynak_adi, "durum": "hata", "kod": r.status_code, "sonTarama": datetime.now().isoformat()})
                continue
            feed = feedparser.parse(r.content)
            durumlar.append({"ad": kaynak_adi, "durum": "ok", "kod": 200, "sonTarama": datetime.now().isoformat()})
            for giris in feed.entries[:40]:
                link = giris.get("link", "")
                baslik = giris.get("title", "")
                ozet = giris.get("summary", "")
                ilan_id = link or baslik
                if not ilan_id or ilan_id in gorulen:
                    continue
                gorulen.add(ilan_id)
                if ilan_uygun_mu(baslik, ozet):
                    yeni_sayisi += 1
                    birlesik = baslik + " " + ozet
                    ilan = {
                        "id": ilan_id,
                        "baslik": baslik,
                        "kurum": kaynak_adi,
                        "birim": birim_bul(birlesik),
                        "kaynak": kaynak_adi,
                        "link": link,
                        "ozet": ozet[:300],
                        "tarih": datetime.now().isoformat()
                    }
                    mevcut_ilanlar.insert(0, ilan)
                    ntfy_gonder(f"Yeni Ilan: {kaynak_adi}", f"{baslik}\n{link}")
        except Exception as e:
            durumlar.append({"ad": kaynak_adi, "durum": "hata", "kod": str(e), "sonTarama": datetime.now().isoformat()})

    kaydet(GORULEN_DOSYA, list(gorulen))
    kaydet(ILANLAR_DOSYA, mevcut_ilanlar[:200])
    kaydet(DURUM_DOSYA, durumlar)

    if ilk_calisma or yeni_sayisi == 0:
        ntfy_gonder("KamuEsle Robot", f"Tarama tamamlandi. Yeni uygun ilan: {yeni_sayisi}. Sistem aktif.")

if __name__ == "__main__":
    main()
