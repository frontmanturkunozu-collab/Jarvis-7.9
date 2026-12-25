# =========================================================
# J.A.R.V.I.S 7.9
# Gemini 3.8 Flash | Kivy | Android 8.1+
# =========================================================

import os
import json
import time
import threading
import datetime
import urllib.request
import urllib.error
import urllib.parse

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.core.window import Window
from kivy.utils import platform

from kivy.uix.floatlayout import FloatLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.image import Image
from kivy.uix.widget import Widget

from kivy.graphics import Color, Rectangle, Ellipse


# =========================================================
# AYARLAR
# =========================================================

APP_VERSION = "7.9"
MODEL = "gemini-3.8-flash"

# Güvenlik: API anahtarı bu dosyada tutulmaz.
# Aynı klasöre jarvis_config.json oluşturup şu içeriği ekle:
# {"gemini_api_key": "BURAYA_KENDI_ANAHTARIN"}
CONFIG_FILE = "jarvis_config.json"

DATA_FILE = "jarvis_7_memory.json"
BACKGROUND_FILE = "jarvis_arka_plan.png"

MAX_HISTORY = 100
MAX_ARCHIVE = 10000
MAX_NOTES = 100
MAX_MEMORIES = 200
MAX_PROCESSES = 12

Window.clearcolor = (0.005, 0.015, 0.045, 1)


# =========================================================
# DOSYA / AYAR YARDIMCILARI
# =========================================================

def app_folder():
    return os.path.dirname(os.path.abspath(__file__))


def load_api_key():
    """API anahtarını kaynak koddan değil, yerel config dosyasından okur."""
    path = os.path.join(app_folder(), CONFIG_FILE)
    try:
        if not os.path.isfile(path):
            return ""
        with open(path, "r", encoding="utf-8") as file:
            config = json.load(file)
        return str(config.get("gemini_api_key", "")).strip()
    except Exception as error:
        print("Ayar dosyası okunamadı:", error)
        return ""


# =========================================================
# TELEFON BİLGİLERİ
# =========================================================

def get_phone_info():
    try:
        from jnius import autoclass
        Build = autoclass("android.os.Build")
        Version = autoclass("android.os.Build$VERSION")
        return (
            "Telefon: " + str(Build.MODEL) + "\n"
            "Marka: " + str(Build.MANUFACTURER) + "\n"
            "Android: " + str(Version.RELEASE) + "\n"
            "SDK: " + str(Version.SDK_INT)
        )
    except Exception as error:
        return "Telefon bilgisi okunamadı: " + str(error)


def get_battery_info():
    try:
        from plyer import battery
        info = battery.status or {}
        level = info.get("percentage", "Bilinmiyor")
        charging = info.get("isCharging", False)
        return (
            "Pil seviyesi: %" + str(level) + "\n"
            "Şarj: " +
            ("Şarj oluyor" if charging else "Şarj olmuyor")
        )
    except Exception as error:
        return "Pil bilgisi okunamadı: " + str(error)


def get_bluetooth_info():
    try:
        from jnius import autoclass
        Adapter = autoclass("android.bluetooth.BluetoothAdapter")
        adapter = Adapter.getDefaultAdapter()

        if adapter is None:
            return "Bluetooth donanımı bulunamadı."

        if adapter.isEnabled():
            return "Bluetooth açık. Eşleştirilmiş cihaz adı izinlere bağlı olarak okunabilir."
        return "Bluetooth kapalı."
    except Exception as error:
        return "Bluetooth okunamadı: " + str(error)


def get_volume_info():
    try:
        from jnius import autoclass
        Activity = autoclass("org.kivy.android.PythonActivity")
        Context = autoclass("android.content.Context")
        AudioManager = autoclass("android.media.AudioManager")

        activity = Activity.mActivity
        audio = activity.getSystemService(Context.AUDIO_SERVICE)
        current = audio.getStreamVolume(AudioManager.STREAM_MUSIC)
        maximum = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)

        return "Medya sesi: " + str(current) + " / " + str(maximum)
    except Exception as error:
        return "Ses bilgisi okunamadı: " + str(error)


# =========================================================
# JARVIS UYGULAMASI
# =========================================================

class JarvisApp(App):

    def build(self):
        self.title = "JARVIS " + APP_VERSION
        self.data_path = os.path.join(self.user_data_dir, DATA_FILE)

        self.busy = False
        self.processes = []
        self.tts = None
        self.tts_ready = False
        self.data = self.load_data()
        self.api_key = load_api_key()

        self.init_tts()

        self.root_layout = FloatLayout()

        # Arka plan görseli
        background_path = os.path.join(app_folder(), BACKGROUND_FILE)
        if os.path.isfile(background_path):
            bg = Image(
                source=background_path,
                allow_stretch=True,
                keep_ratio=False,
                opacity=0.38
            )
            self.root_layout.add_widget(bg)

        # Koyu katman
        dark_layer = Widget()
        with dark_layer.canvas:
            Color(0.005, 0.018, 0.055, 0.72)
            self.dark_rect = Rectangle(
                pos=self.root_layout.pos,
                size=self.root_layout.size
            )
        self.root_layout.add_widget(dark_layer)
        self.root_layout.bind(pos=self.update_dark, size=self.update_dark)

        self.main = BoxLayout(
            orientation="vertical",
            padding=dp(9),
            spacing=dp(6)
        )
        self.root_layout.add_widget(self.main)

        # Başlık
        self.header = Label(
            text=(
                "[b]J.A.R.V.I.S " + APP_VERSION + "[/b]\n"
                "[color=55bbff]KİŞİSEL YAPAY ZEKA SİSTEMİ[/color]"
            ),
            markup=True,
            font_size="20sp",
            size_hint_y=None,
            height=dp(62),
            color=(0.85, 0.95, 1, 1)
        )
        self.main.add_widget(self.header)

        # Kısayollar
        shortcuts = BoxLayout(
            size_hint_y=None,
            height=dp(39),
            spacing=dp(4)
        )
        commands = [
            ("TELEFON", "telefon bilgisi"),
            ("PİL", "pil durumu"),
            ("BLUETOOTH", "bluetooth durumu"),
            ("GEÇMİŞ", "sohbet geçmişi")
        ]

        for name, command in commands:
            btn = Button(
                text=name,
                font_size="9sp",
                background_normal="",
                background_color=(0.015, 0.16, 0.38, 1),
                color=(0.8, 0.94, 1, 1)
            )
            btn.bind(
                on_press=lambda instance, c=command: self.quick_command(c)
            )
            shortcuts.add_widget(btn)

        self.main.add_widget(shortcuts)

        # JARVIS küresi
        self.orb_area = FloatLayout(size_hint_y=1)

        with self.orb_area.canvas.before:
            Color(0.02, 0.22, 0.65, 0.13)
            self.orb_glow = Ellipse()

            Color(0.015, 0.30, 0.75, 0.24)
            self.orb_middle = Ellipse()

            Color(0.008, 0.045, 0.15, 0.96)
            self.orb_inside = Ellipse()

            Color(0.10, 0.65, 1.0, 0.95)
            self.orb_ring = Ellipse()

            Color(0.008, 0.035, 0.12, 1)
            self.orb_core = Ellipse()

        self.orb_area.bind(pos=self.update_orb, size=self.update_orb)

        self.orb_message = Label(
            text="Merhaba efendim.\nJARVIS " + APP_VERSION + " hazır.",
            font_size="16sp",
            color=(0.88, 0.96, 1, 1),
            halign="center",
            valign="middle",
            size_hint=(0.70, 0.55),
            pos_hint={"center_x": 0.5, "center_y": 0.5},
            outline_width=1,
            outline_color=(0.02, 0.25, 0.65, 1)
        )
        self.orb_message.bind(
            size=lambda instance, size: setattr(instance, "text_size", size)
        )
        self.orb_area.add_widget(self.orb_message)
        self.main.add_widget(self.orb_area)

        # Mesaj girişi
        self.input = TextInput(
            hint_text="Efendim, nasıl yardımcı olabilirim?",
            multiline=False,
            size_hint_y=None,
            height=dp(48),
            font_size="15sp",
            background_normal="",
            background_active="",
            background_color=(0.015, 0.045, 0.12, 1),
            foreground_color=(0.9, 0.97, 1, 1),
            hint_text_color=(0.40, 0.62, 0.80, 1),
            cursor_color=(0.2, 0.7, 1, 1)
        )
        self.input.bind(on_text_validate=self.send_message)
        self.main.add_widget(self.input)

        # Gönder butonu
        self.send_button = Button(
            text="GÖNDER",
            size_hint_y=None,
            height=dp(44),
            font_size="14sp",
            background_normal="",
            background_color=(0.015, 0.22, 0.65, 1),
            color=(0.9, 0.97, 1, 1)
        )
        self.send_button.bind(on_press=self.send_message)
        self.main.add_widget(self.send_button)

        # Durum
        self.status = Label(
            text="JARVIS " + APP_VERSION + " hazır.",
            size_hint_y=None,
            height=dp(24),
            font_size="11sp",
            color=(0.45, 0.78, 1, 1)
        )
        self.main.add_widget(self.status)

        self.log("JARVIS " + APP_VERSION + " başlatıldı.")
        if not self.api_key:
            self.log("Gemini API anahtarı yapılandırılmamış.")

        self.add_message(
            "JARVIS",
            "Merhaba efendim. JARVIS " + APP_VERSION + " hizmetinizde."
        )

        Clock.schedule_interval(self.battery_warning, 5)
        return self.root_layout

    # =================================================
    # GÖRSEL GÜNCELLEMELERİ
    # =================================================

    def update_dark(self, *args):
        self.dark_rect.pos = self.root_layout.pos
        self.dark_rect.size = self.root_layout.size

    def update_orb(self, *args):
        width = self.orb_area.width
        height = self.orb_area.height

        diameter = min(width * 0.90, height * 0.92, dp(330))
        x = self.orb_area.center_x - diameter / 2
        y = self.orb_area.center_y - diameter / 2

        self.orb_glow.pos = (x - dp(15), y - dp(15))
        self.orb_glow.size = (diameter + dp(30), diameter + dp(30))

        self.orb_middle.pos = (x - dp(8), y - dp(8))
        self.orb_middle.size = (diameter + dp(16), diameter + dp(16))

        self.orb_inside.pos = (x, y)
        self.orb_inside.size = (diameter, diameter)

        self.orb_ring.pos = (x + dp(4), y + dp(4))
        self.orb_ring.size = (diameter - dp(8), diameter - dp(8))

        self.orb_core.pos = (x + dp(9), y + dp(9))
        self.orb_core.size = (diameter - dp(18), diameter - dp(18))

    # =================================================
    # HAFIZA VE ESKİ SÜRÜM AKTARIMI
    # =================================================

    def load_data(self):
        data = {
            "gecmis": [],
            "sohbet_arsivi": [],
            "tarihsiz_eski_sohbetler": [],
            "notlar": [],
            "hafiza": [],
            "ayarlar": {"ses": True, "hafiza": True},
            "aktarim_77_tamam": False
        }

        if not os.path.exists(self.data_path):
            return data

        try:
            with open(self.data_path, "r", encoding="utf-8") as file:
                old = json.load(file)

            if not isinstance(old, dict):
                return data

            for key in [
                "gecmis",
                "sohbet_arsivi",
                "tarihsiz_eski_sohbetler",
                "notlar",
                "hafiza",
                "ayarlar"
            ]:
                if key in old and isinstance(old[key], (list, dict)):
                    data[key] = old[key]

            # 7.7 ve önceki sohbetleri yalnızca bir kez aktar.
            if not old.get("aktarim_77_tamam", False):
                archive = data["sohbet_arsivi"]
                undated = data["tarihsiz_eski_sohbetler"]

                known = set()
                for item in archive:
                    if isinstance(item, dict):
                        known.add((
                            item.get("rol"),
                            item.get("metin"),
                            item.get("zaman")
                        ))

                for item in old.get("gecmis", []):
                    if not isinstance(item, dict):
                        continue

                    role = item.get("rol", "Bilinmiyor")
                    message = item.get("metin", "")
                    stamp = item.get("zaman")

                    if not message:
                        continue

                    if stamp:
                        identity = (role, message, stamp)
                        if identity not in known:
                            archive.append({
                                "rol": role,
                                "metin": message,
                                "zaman": stamp
                            })
                            known.add(identity)
                    else:
                        undated.append({
                            "rol": role,
                            "metin": message
                        })

                data["aktarim_77_tamam"] = True

            data["gecmis"] = data["gecmis"][-MAX_HISTORY:]
            data["sohbet_arsivi"] = data["sohbet_arsivi"][-MAX_ARCHIVE:]
            data["notlar"] = data["notlar"][-MAX_NOTES:]
            data["hafiza"] = data["hafiza"][-MAX_MEMORIES:]

        except Exception as error:
            print("Hafıza yükleme hatası:", error)

        return data

    def save_data(self):
        try:
            self.data["gecmis"] = self.data["gecmis"][-MAX_HISTORY:]
            self.data["sohbet_arsivi"] = self.data["sohbet_arsivi"][-MAX_ARCHIVE:]
            self.data["notlar"] = self.data["notlar"][-MAX_NOTES:]
            self.data["hafiza"] = self.data["hafiza"][-MAX_MEMORIES:]

            temp_path = self.data_path + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as file:
                json.dump(
                    self.data,
                    file,
                    ensure_ascii=False,
                    indent=2
                )
            os.replace(temp_path, self.data_path)
        except Exception as error:
            print("Kayıt hatası:", error)

    # =================================================
    # İŞLEM GÜNLÜĞÜ
    # =================================================

    def log(self, message):
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.processes.append(stamp + " | " + str(message))
        self.processes = self.processes[-MAX_PROCESSES:]

    def show_processes(self):
        if not self.processes:
            return "İşlem günlüğü boş."
        return "2211 İŞLEM GÜNLÜĞÜ\n\n" + "\n".join(self.processes)

    # =================================================
    # MESAJ SİSTEMİ
    # =================================================

    def add_message(self, role, message):
        message = str(message)
        item = {
            "rol": role,
            "metin": message,
            "zaman": datetime.datetime.now().isoformat(timespec="seconds")
        }

        self.data["gecmis"].append(item)
        self.data["gecmis"] = self.data["gecmis"][-MAX_HISTORY:]

        self.data["sohbet_arsivi"].append(item.copy())
        self.data["sohbet_arsivi"] = self.data["sohbet_arsivi"][-MAX_ARCHIVE:]

        if hasattr(self, "orb_message"):
            self.orb_message.text = message

        self.save_data()

        if role == "JARVIS":
            self.speak(message)

    # =================================================
    # TÜRKÇE SES SİSTEMİ
    # =================================================

    def init_tts(self):
        if platform != "android":
            return

        try:
            from jnius import autoclass

            Activity = autoclass("org.kivy.android.PythonActivity")
            TextToSpeech = autoclass("android.speech.tts.TextToSpeech")
            Locale = autoclass("java.util.Locale")

            activity = Activity.mActivity

            def ready(status):
                try:
                    if status == TextToSpeech.SUCCESS:
                        language_result = self.tts.setLanguage(Locale("tr", "TR"))
                        self.tts_ready = language_result >= 0
                except Exception as error:
                    print("TTS hazırlık hatası:", error)

            self.tts = TextToSpeech(activity, ready)

        except Exception as error:
            print("TTS başlatılamadı:", error)

    def speak(self, message):
        if not self.data.get("ayarlar", {}).get("ses", True):
            return
        if not self.tts or not self.tts_ready:
            return
        try:
            self.tts.speak(str(message), 0, None)
        except Exception as error:
            print("Ses hatası:", error)

    # =================================================
    # MESAJ GÖNDERME
    # =================================================

    def quick_command(self, command):
        self.input.text = command
        self.send_message()

    def send_message(self, *args):
        if self.busy:
            return

        message = self.input.text.strip()
        if not message:
            return

        self.input.text = ""
        self.add_message("Sen", message)
        self.log("Komut: " + message[:70])

        local_response = self.local_command(message)
        if local_response is not None:
            self.add_message("JARVIS", local_response)
            self.status.text = "Yerel komut tamamlandı."
            return

        if not self.api_key:
            response = (
                "Efendim, Gemini API anahtarı ayarlanmamış.\n"
                "jarvis_config.json dosyasına kendi anahtarınızı ekleyin."
            )
            self.add_message("JARVIS", response)
            self.status.text = "API anahtarı bekleniyor."
            return

        self.busy = True
        self.send_button.disabled = True
        self.status.text = "Gemini " + MODEL + " düşünüyor..."

        threading.Thread(
            target=self.ask_gemini,
            args=(message,),
            daemon=True
        ).start()

    # =================================================
    # YEREL KOMUTLAR
    # =================================================

    def local_command(self, message):
        q = message.lower().strip()

        if q in ["saat", "saat kaç"]:
            return datetime.datetime.now().strftime("Saat: %H:%M")

        if q in ["tarih", "bugün tarih ne"]:
            return datetime.datetime.now().strftime("Tarih: %d.%m.%Y")

        if q in ["telefon bilgisi", "telefonumu tanıt"]:
            return get_phone_info()

        if q in ["pil", "pil durumu", "batarya", "şarj kaç"]:
            return get_battery_info()

        if q in ["bluetooth", "bluetooth durumu"]:
            return get_bluetooth_info()

        if q in ["ses", "ses seviyesi", "medya sesi"]:
            return get_volume_info()

        if q == "2211":
            return self.show_processes()

        if q in ["ses aç", "ses kapat"]:
            self.data["ayarlar"]["ses"] = (q == "ses aç")
            self.save_data()
            return "Sesli yanıt açıldı." if q == "ses aç" else "Sesli yanıt kapatıldı."

        if q.startswith("not al "):
            note = message[7:].strip()
            if note:
                self.data["notlar"].append(note)
                self.data["notlar"] = self.data["notlar"][-MAX_NOTES:]
                self.save_data()
                return "Notunuz kaydedildi efendim."

        if q in ["notlarımı göster", "notlarım"]:
            if not self.data["notlar"]:
                return "Henüz notunuz yok."
            return "\n".join(
                str(index + 1) + ". " + str(note)
                for index, note in enumerate(self.data["notlar"])
            )

        if q.startswith("hatırla "):
            memory = message[8:].strip()
            if memory:
                self.data["hafiza"].append(memory)
                self.data["hafiza"] = self.data["hafiza"][-MAX_MEMORIES:]
                self.save_data()
                return "Bilgiyi özel hafızama kaydettim."

        if q.startswith("unut "):
            term = q[5:].strip()
            old_count = len(self.data["hafiza"])
            self.data["hafiza"] = [
                item for item in self.data["hafiza"]
                if term not in str(item).lower()
            ]
            self.save_data()
            removed = old_count - len(self.data["hafiza"])
            return (
                str(removed) + " hafıza kaydı silindi."
                if removed else "Eşleşen hafıza kaydı bulunamadı."
            )

        if q in ["hafızanı göster", "hafızamı göster"]:
            if not self.data["hafiza"]:
                return "Özel hafızam boş."
            return "\n".join(
                str(index + 1) + ". " + str(item)
                for index, item in enumerate(self.data["hafiza"])
            )

        if q.startswith("hafızada ara "):
            term = q[len("hafızada ara "):].strip()
            found = [
                str(item) for item in self.data["hafiza"]
                if term in str(item).lower()
            ]
            return "\n".join(found) if found else "Sonuç bulunamadı."

        if q in ["sohbet geçmişi", "sohbet arşivi"]:
            return self.archive_days()

        if q in ["dünkü sohbet", "dün ne konuştuk"]:
            day = (
                datetime.datetime.now() - datetime.timedelta(days=1)
            ).strftime("%Y-%m-%d")
            return self.archive_date(day)

        if q == "bugünkü sohbet":
            return self.archive_date(
                datetime.datetime.now().strftime("%Y-%m-%d")
            )

        if q in ["eski sohbetler", "tarihsiz eski sohbetler"]:
            return self.undated_archive()

        if q.startswith("eski sohbet ara "):
            term = q[len("eski sohbet ara "):].strip()
            found = [
                item for item in self.data["tarihsiz_eski_sohbetler"]
                if term in item.get("metin", "").lower()
            ]
            return self.format_archive(found)

        if q.startswith("sohbet ara "):
            term = q[len("sohbet ara "):].strip()
            found = [
                item for item in self.data["sohbet_arsivi"]
                if term in item.get("metin", "").lower()
            ]
            return self.format_archive(found)

        if q.startswith("sohbet "):
            date_text = q[7:].strip()
            try:
                day = datetime.datetime.strptime(
                    date_text, "%d.%m.%Y"
                ).strftime("%Y-%m-%d")
                return self.archive_date(day)
            except Exception:
                return "Tarih biçimi GG.AA.YYYY olmalı."

        if q in ["yardım", "yardim", "komutlar"]:
            return (
                "JARVIS KOMUTLARI\n\n"
                "telefon bilgisi\npil durumu\nbluetooth durumu\n"
                "ses seviyesi\nsaat\ntarih\nnot al ...\n"
                "notlarımı göster\nhatırla ...\nunut ...\n"
                "hafızanı göster\nhafızada ara ...\n"
                "sohbet geçmişi\ndünkü sohbet\nbugünkü sohbet\n"
                "sohbet GG.AA.YYYY\nsohbet ara ...\n"
                "eski sohbetler\neski sohbet ara ...\n"
                "2211\nses aç / ses kapat"
            )

        return None

    # =================================================
    # SOHBET ARŞİVİ
    # =================================================

    def archive_days(self):
        days = set()
        for item in self.data["sohbet_arsivi"]:
            stamp = item.get("zaman", "")
            if len(stamp) >= 10:
                days.add(stamp[:10])

        if not days:
            return "Arşivde kayıtlı gün bulunamadı."

        return "SOHBET GÜNLERİ\n\n" + "\n".join(
            sorted(days, reverse=True)
        )

    def archive_date(self, day):
        found = [
            item for item in self.data["sohbet_arsivi"]
            if item.get("zaman", "").startswith(day)
        ]
        return self.format_archive(found)

    def undated_archive(self):
        return self.format_archive(self.data["tarihsiz_eski_sohbetler"])

    def format_archive(self, items):
        if not items:
            return "Kayıt bulunamadı."

        output = []
        for item in items[-50:]:
            role = item.get("rol", "Bilinmiyor")
            message = item.get("metin", "")
            stamp = item.get("zaman", "")
            output.append(
                (stamp + " " if stamp else "") + role + ": " + message
            )
        return "\n\n".join(output)

    # =================================================
    # PİL UYARISI
    # =================================================

    def battery_warning(self, dt):
        try:
            from plyer import battery
            info = battery.status or {}
            level = info.get("percentage")

            if level is None:
                return

            charging = info.get("isCharging", False)
            if charging:
                self.status.color = (0.45, 0.78, 1, 1)
                return

            if level <= 5:
                self.status.color = (
                    (1, 0.1, 0.1, 1)
                    if int(time.time() * 2) % 2 == 0
                    else (0.4, 0, 0, 1)
                )
                self.status.text = "KRİTİK PİL: %" + str(level)

            elif level <= 15:
                self.status.color = (
                    (1, 0.2, 0.2, 1)
                    if int(time.time()) % 2 == 0
                    else (0.5, 0.1, 0.1, 1)
                )
                self.status.text = "DÜŞÜK PİL: %" + str(level)

            else:
                self.status.color = (0.45, 0.78, 1, 1)
                self.status.text = "JARVIS " + APP_VERSION + " hazır."

        except Exception:
            pass

    # =================================================
    # GEMINI API
    # =================================================

    def ask_gemini(self, message):
        try:
            if not self.api_key:
                raise Exception("Gemini API anahtarı bulunamadı.")

            key = urllib.parse.quote(self.api_key, safe="")
            url = (
                "https://generativelanguage.googleapis.com/"
                "v1beta/models/" + MODEL +
                ":generateContent?key=" + key
            )

            system_instruction = {
                "parts": [{
                    "text": (
                        "Sen JARVIS adlı Türkçe kişisel asistansın. "
                        "Kullanıcıya saygılı ve anlaşılır cevap ver. "
                        "Kullanıcıya efendim diye hitap edebilirsin. "
                        "Bilmediğin bilgileri uydurma. "
                        "Telefon ayarlarını değiştirdiğini iddia etme. "
                        "Yalnızca gerçekten yaptığın işlemleri bildir. "
                        "Kısa ve anlaşılır konuş."
                    )
                }]
            }

            # Arka plan iş parçacığında veri listesinin kopyasını al.
            history = list(self.data["gecmis"][-30:])
            contents = []

            for item in history:
                role = item.get("rol", "")
                text_value = item.get("metin", "").strip()
                if not text_value:
                    continue

                if role == "Sen":
                    api_role = "user"
                elif role == "JARVIS":
                    api_role = "model"
                else:
                    continue

                if not contents and api_role != "user":
                    continue

                if contents and contents[-1]["role"] == api_role:
                    contents[-1]["parts"][0]["text"] += "\n\n" + text_value
                else:
                    contents.append({
                        "role": api_role,
                        "parts": [{"text": text_value}]
                    })

            while contents and contents[-1]["role"] != "user":
                contents.pop()

            if not contents:
                contents = [{
                    "role": "user",
                    "parts": [{"text": message}]
                }]

            payload = {
                "systemInstruction": system_instruction,
                "contents": contents,
                "generationConfig": {"maxOutputTokens": 1200}
            }

            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            last_error = "Bilinmeyen bağlantı hatası."

            for attempt in range(3):
                try:
                    request = urllib.request.Request(
                        url,
                        data=body,
                        headers={"Content-Type": "application/json"},
                        method="POST"
                    )

                    with urllib.request.urlopen(request, timeout=45) as response:
                        result = json.loads(
                            response.read().decode("utf-8")
                        )

                    candidates = result.get("candidates", [])
                    if not candidates:
                        raise Exception(
                            "Gemini boş yanıt verdi. Güvenlik filtresi veya model yanıtı kontrol edilmeli."
                        )

                    parts = candidates[0].get("content", {}).get("parts", [])
                    answer_parts = [
                        part.get("text", "")
                        for part in parts
                        if part.get("text")
                    ]
                    answer = "\n".join(answer_parts).strip()

                    if not answer:
                        raise Exception("Gemini yanıtında metin bulunamadı.")

                    Clock.schedule_once(
                        lambda dt, result_text=answer:
                        self.gemini_success(result_text)
                    )
                    return

                except urllib.error.HTTPError as error:
                    detail = error.read().decode(
                        "utf-8", errors="replace"
                    )
                    last_error = "HTTP " + str(error.code) + ": " + detail[:500]

                    if error.code not in [429, 500, 502, 503, 504]:
                        break

                except Exception as error:
                    last_error = str(error)

                if attempt < 2:
                    time.sleep(2 * (attempt + 1))

            raise Exception(last_error)

        except Exception as error:
            error_text = str(error)
            Clock.schedule_once(
                lambda dt, err=error_text: self.gemini_error(err)
            )

    # =================================================
    # GEMINI SONUÇLARI
    # =================================================

    def gemini_success(self, answer):
        self.add_message("JARVIS", answer)
        self.log("Gemini cevabı alındı.")
        self.status.text = "Gemini bağlantısı hazır."
        self.busy = False
        self.send_button.disabled = False

    def gemini_error(self, error):
        self.add_message(
            "JARVIS",
            "Efendim, bağlantı başarısız.\n\n" + str(error)
        )
        self.log("Gemini hatası: " + str(error)[:100])
        self.status.text = "Bağlantı hatası."
        self.busy = False
        self.send_button.disabled = False

    # =================================================
    # KAPANIŞ
    # =================================================

    def on_stop(self):
        self.save_data()
        try:
            if self.tts:
                self.tts.shutdown()
        except Exception:
            pass


# =========================================================
# BAŞLAT
# =========================================================

if __name__ == "__main__":
    JarvisApp().run()
