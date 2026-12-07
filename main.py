import datetime
import re
import os, sys, time, shutil
import ssl
import random
import math
import serial
ssl._create_default_https_context = ssl._create_unverified_context
if getattr(sys, 'frozen', False):
    application_path = os.path.dirname(sys.executable)
    running_mode = 'Frozen/executable'
else:
    try:
        app_full_path = os.path.realpath(__file__)
        application_path = os.path.dirname(app_full_path)
        running_mode = "Non-interactive"
    except NameError:
        application_path = os.getcwd()
        running_mode = 'Interactive'
logger_name = f'app.log'
logger_dir = os.path.join(application_path, "logs")

# ---------------- Skala tampilan seragam di semua laptop ----------------
# Tata letak dirancang untuk layar 1440 x 900 dp. Banyak elemen memakai tinggi tetap (dp),
# sehingga di layar yang lebih pendek (mis. 1366x768, atau 1920x1080 dengan scaling 150%)
# tombol terdorong keluar dan hilang. Karena itu density dp diatur dari resolusi layar,
# supaya layar selalu setara 1440 x 900 dp dan tampilan sama di semua laptop.
# Harus dijalankan sebelum Kivy di-import. Bisa ditimpa dengan env KIVY_METRICS_DENSITY.
DESAIN_LEBAR_DP = 1440
DESAIN_TINGGI_DP = 900


def atur_density_layar():
    if 'KIVY_METRICS_DENSITY' in os.environ or sys.platform != 'win32':
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # resolusi fisik, bukan hasil scaling Windows
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
        lebar = ctypes.windll.user32.GetSystemMetrics(0)
        tinggi = ctypes.windll.user32.GetSystemMetrics(1)
        if lebar > 0 and tinggi > 0:
            density = min(lebar / DESAIN_LEBAR_DP, tinggi / DESAIN_TINGGI_DP)
            os.environ['KIVY_METRICS_DENSITY'] = f"{density:.4f}"
    except Exception:
        pass   # tetap jalan dengan density bawaan Windows


atur_density_layar()

from kivy.config import Config
Config.set('kivy', 'keyboard_mode', 'system')

from kivy.logger import Logger
from kivy.clock import Clock
from kivy.properties import StringProperty
import hashlib, threading
from kivy.lang import Builder
from kivy.core.window import Window
from kivy.core.text import LabelBase
from kivy.uix.screenmanager import ScreenManager
from kivymd.font_definitions import theme_font_styles
from kivymd.uix.screen import MDScreen
from kivymd.uix.card import MDCard
from kivy.metrics import dp
from kivymd.toast import toast
from kivymd.app import MDApp
import numpy as np
import configparser, mysql.connector
import serial.tools.list_ports
import threading
from kivy.clock import mainthread
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.label import MDLabel
from kivy.properties import NumericProperty, ListProperty, StringProperty, BooleanProperty
from kivymd.uix.button import MDFillRoundFlatButton
import bcrypt
from fpdf import FPDF
from fpdf.enums import XPos, YPos

dt_id_user = 0
dt_user = ""
dt_foto_user = ""

colors = {

    "Red"   : {"A200": "#FF2A2A","A500": "#FF8080","A700": "#FFD5D5",},
    "Gray"  : {"200": "#CCCCCC","500": "#ECECEC","700": "#F9F9F9",},
    "Blue"  : {"200": "#4471C4","500": "#5885D8","700": "#6C99EC",},
    "Green" : {"200": "#2CA02C","500": "#2DB97F", "700": "#D5FFD5",},
    "Yellow": {"200": "#ffD42A","500": "#ffE680","700": "#fff6D5",},
    "Light" : {"StatusBar": "E0E0E0","AppBar": "#202020","Background": "#EEEEEE","CardsDialogs": "#FFFFFF","FlatButtonDown": "#CCCCCC",},
    "Dark"  : {"StatusBar": "101010","AppBar": "#E0E0E0","Background": "#111111","CardsDialogs": "#222222","FlatButtonDown": "#DDDDDD",},
}

config_name = 'config.ini'
# Template config shipped next to the executable (install folder, e.g. Program Files).
# That folder is not writable by a standard user at runtime, so any config value the
# app updates while running (calibration ADC values, etc.) must live somewhere else.
default_config_path = os.path.join(application_path, config_name)

user_data_dir = os.path.join(os.getenv('LOCALAPPDATA') or os.path.expanduser('~'), 'VIIMS-DieselOpacityMeter')
os.makedirs(user_data_dir, exist_ok=True)
config_full_path = os.path.join(user_data_dir, config_name)

if not os.path.exists(config_full_path) and os.path.exists(default_config_path):
    shutil.copyfile(default_config_path, config_full_path)

config = configparser.ConfigParser()
config.read(config_full_path)

## App Setting
APP_TITLE = config['app']['APP_TITLE']
APP_SUBTITLE = config['app']['APP_SUBTITLE']
IMG_LOGO_PEMKAB = config['app']['IMG_LOGO_PEMKAB']
IMG_LOGO_DISHUB = config['app']['IMG_LOGO_DISHUB']
LB_PEMKAB = config['app']['LB_PEMKAB']
LB_DISHUB = config['app']['LB_DISHUB']
LB_UNIT = config['app']['LB_UNIT']
LB_UNIT_ADDRESS = config['app']['LB_UNIT_ADDRESS']

# SQL setting
DB_HOST = "187.77.112.162"
DB_USER = "IntegrasiPnd@"
DB_PASSWORD = "@PndIntegrated26"
DB_NAME = "pkbpandeglang"

TB_DATA = "tb_cekident"
TB_USER = "users"
TB_MERK = "merk"
TB_BAHAN_BAKAR = "bahanbakar"
TB_WARNA = "warna"
TB_DATA_MASTER = "identkendaraan"

FTP_HOST = "187.117.112.162"
FTP_USER = "root"
FTP_PASS = "@SorongNew2026"

# Koneksi serial ke alat (firmware/OpacityMeter)
SERIAL_BAUDRATE = 115200
PING_INTERVAL_S = 1.0       # firmware mematikan heater jika tidak ada PING > 5 detik
# Rentang suhu tabung yang ditampilkan & syarat tombol START: 70-90 C.
SUHU_UJI_MIN = 70.0
SUHU_UJI_MAX = 90.0
# Kontrol heater (auto warming) sebenarnya 75-90 C, lebih sempit dari rentang uji, supaya
# suhu punya cadangan di atas 70 C. Heater tetap dikontrol selama MEASURING & PURGING.
TEMP_HEATER_ON = 75.0       # auto warming: heater ON di bawah/sama dengan suhu ini
TEMP_HEATER_OFF = 90.0      # auto warming: heater OFF di atas/sama dengan suhu ini

# Bit status dari firmware (kolom ke-7 data serial)
ST_NTC_ERR = 0x01
ST_TC_ERR = 0x02
ST_PRES_ERR = 0x04
ST_OVERTEMP = 0x08
ST_COMM_LOST = 0x10
ST_CAL_ERR = 0x20
ST_HEATER_ON = 0x40
ST_SOLENOID_ON = 0x80
ST_ERROR_MESSAGES = [
    (ST_NTC_ERR, "sensor suhu tabung error, heater dimatikan"),
    (ST_TC_ERR, "sensor suhu gas error"),
    (ST_PRES_ERR, "sensor tekanan tidak merespons"),
    (ST_OVERTEMP, "suhu tabung terlalu tinggi, heater dimatikan"),
    (ST_CAL_ERR, "kalibrasi tidak valid (ADC terang harus > ADC gelap)"),
]
ST_ERROR_MASK = ST_NTC_ERR | ST_TC_ERR | ST_PRES_ERR | ST_OVERTEMP | ST_CAL_ERR

# ---------------- Database ----------------
mydb = None
db_lock = threading.Lock()   # satu koneksi MySQL dipakai bergantian oleh thread latar belakang


def get_db():
    """Kembalikan koneksi MySQL yang masih hidup.

    Koneksi yang putus karena lama idle (wait_timeout server) otomatis disambung ulang,
    sehingga SAVE tidak gagal walaupun operator lama berada di layar uji.
    autocommit=True supaya setiap SELECT melihat data terbaru (tanpa autocommit, koneksi
    yang dipakai ulang akan terus membaca snapshot transaksi lama).
    """
    global mydb
    if mydb is not None:
        try:
            mydb.ping(reconnect=True, attempts=2, delay=1)
            return mydb
        except Exception as e:
            Logger.warning(f"Database: koneksi lama tidak bisa dipakai, membuat koneksi baru ({e})")
    mydb = mysql.connector.connect(host=DB_HOST, user=DB_USER, password=DB_PASSWORD,
                                   database=DB_NAME, use_pure=True, autocommit=True,
                                   connection_timeout=10)
    return mydb


def run_db_task(work, on_success, on_error=None):
    """Jalankan work(db) di thread latar belakang supaya UI tidak freeze saat jaringan lambat.

    on_success(hasil) dan on_error(exception) dipanggil kembali di thread UI.
    """
    def runner():
        try:
            with db_lock:
                result = work(get_db())
        except Exception as e:
            Logger.error(f"Database: {e}")
            if on_error:
                Clock.schedule_once(lambda dt, err=e: on_error(err))
            return
        Clock.schedule_once(lambda dt: on_success(result))
    threading.Thread(target=runner, daemon=True).start()


def save_config():
    with open(config_full_path, 'w') as configfile:
        config.write(configfile)


# ---------------- Waktu pengujian ----------------
# Diatur dari layar Kalibrasi (WAKTU PENGUJIAN -> SIMPAN), disimpan ke config.ini section
# [pengujian] dan langsung berlaku untuk pengujian berikutnya. Kalau belum pernah disimpan,
# dipakai nilai default di bawah.
WAKTU_PENGUJIAN_DEFAULT = {
    'waktu_ukur': 10.0,            # lama MEASURING (detik)
    'waktu_purging': 5.0,          # purging otomatis setelah MEASURING (detik)
    'waktu_purging_manual': 20.0,  # tombol PURGING kuning (detik)
}
WAKTU_PENGUJIAN_MIN = 1.0
WAKTU_PENGUJIAN_MAX = 300.0


def baca_waktu_pengujian(key):
    default = WAKTU_PENGUJIAN_DEFAULT[key]
    try:
        nilai = config.getfloat('pengujian', key, fallback=default)
    except ValueError:
        Logger.warning(f"Config: [pengujian] {key} bukan angka, pakai default {default:g} detik")
        return default
    if not WAKTU_PENGUJIAN_MIN <= nilai <= WAKTU_PENGUJIAN_MAX:
        Logger.warning(f"Config: [pengujian] {key}={nilai:g} di luar batas, pakai default {default:g} detik")
        return default
    return nilai


def baca_heater_saat_uji():
    """config.ini [pengujian] heater_saat_uji:
    on  = heater tetap dikontrol auto warming (75-90 C) selama MEASURING & PURGING
    off = heater dimatikan saat START, auto warming jalan lagi setelah purging selesai
    Kalau belum ada, ditulis 'on' supaya bisa langsung diedit di config.ini."""
    try:
        if not config.has_section('pengujian'):
            config.add_section('pengujian')
        if not config.has_option('pengujian', 'heater_saat_uji'):
            config.set('pengujian', 'heater_saat_uji', 'on')
            save_config()
        nilai = config.getboolean('pengujian', 'heater_saat_uji')
    except ValueError:
        Logger.warning("Config: [pengujian] heater_saat_uji harus on/off, pakai 'on'")
        nilai = True
    except OSError as e:
        Logger.warning(f"Config: gagal menulis heater_saat_uji ({e}), pakai 'on'")
        nilai = True
    Logger.info(f"Config: heater saat pengujian = {'ON' if nilai else 'OFF'}")
    return nilai


HEATER_SAAT_UJI = baca_heater_saat_uji()
WAKTU_UKUR = baca_waktu_pengujian('waktu_ukur')
WAKTU_PURGING = baca_waktu_pengujian('waktu_purging')
WAKTU_PURGING_MANUAL = baca_waktu_pengujian('waktu_purging_manual')


# ---------------- Laporan PDF ----------------
def _pdf_teks(nilai):
    """Font bawaan FPDF hanya mendukung latin-1; karakter lain diganti '?' agar tidak error."""
    return str(nilai).encode('latin-1', 'replace').decode('latin-1')


def _pdf_cell(pdf, w, h, teks, size=9.0, style='', align='L', border=1, fill=False, min_size=6.0):
    """Cell yang mengecilkan huruf otomatis supaya teks tidak terpotong / keluar kotak."""
    teks = _pdf_teks(teks)
    ukuran = size
    pdf.set_font('Helvetica', style, ukuran)
    while pdf.get_string_width(teks) > w - 2 and ukuran > min_size:
        ukuran -= 0.25
        pdf.set_font('Helvetica', style, ukuran)
    while pdf.get_string_width(teks) > w - 2 and len(teks) > 4:   # masih terlalu panjang: potong rapi
        teks = teks[:-4] + '...'
    pdf.cell(w, h, teks, border=border, align=align, fill=fill, new_x=XPos.RIGHT, new_y=YPos.TOP)


def _pdf_baris_tabel(pdf, kolom, h_min=7.0, size=9.0):
    """Satu baris tabel; teks yang terlalu panjang dibungkus ke baris berikutnya (tidak dipotong).

    kolom: list of (lebar, teks, style, fill). Tinggi baris menyesuaikan sel dengan teks terpanjang.
    """
    lh = 4.2
    isi = []
    for w, teks, style, fill in kolom:
        teks = _pdf_teks(teks)
        pdf.set_font('Helvetica', style, size)
        lines = pdf.multi_cell(w, lh, teks, dry_run=True, output="LINES", padding=(0, 1.2))
        isi.append((w, teks, style, fill, max(1, len(lines))))
    h = max(h_min, max(n for *_, n in isi) * lh + 2.6)

    x0, y0 = pdf.get_x(), pdf.get_y()
    if y0 + h > pdf.h - pdf.b_margin:   # baris tidak muat: pindah halaman
        pdf.add_page()
        x0, y0 = pdf.get_x(), pdf.get_y()
    x = x0
    for w, teks, style, fill, n in isi:
        pdf.rect(x, y0, w, h, style='DF' if fill else 'D')
        pdf.set_font('Helvetica', style, size)
        pdf.set_xy(x, y0 + (h - n * lh) / 2)
        pdf.multi_cell(w, lh, teks, border=0, align='L', padding=(0, 1.2),
                       new_x=XPos.RIGHT, new_y=YPos.TOP)
        x += w
    pdf.set_xy(x0, y0 + h)


def _format_kg(nilai):
    try:
        return f"{float(str(nilai).replace(',', '.')):,.0f} kg".replace(',', '.')
    except ValueError:
        return f"{nilai} kg" if str(nilai).strip() else "-"


def buat_pdf_hasil_uji(d, pdf_path):
    """Buat laporan hasil uji opasitas (A4 portrait) dari dict data `d`."""
    KIRI, LEBAR = 15.0, 180.0
    lulus = d['hasil'] == "LULUS"

    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(KIRI, 12, KIRI)
    pdf.add_page()
    pdf.set_draw_color(60, 60, 60)
    pdf.set_line_width(0.2)

    # ---- KOP: logo kiri & kanan, teks di tengah (lebar dibatasi agar tidak menabrak logo)
    pdf.image(f"assets/images/{IMG_LOGO_DISHUB}", x=KIRI, y=10, w=22)
    pdf.image(f"assets/images/{IMG_LOGO_PEMKAB}", x=KIRI + LEBAR - 22, y=10, w=22)
    x_kop, w_kop = KIRI + 26, LEBAR - 52
    pdf.set_xy(x_kop, 11)
    for teks, size, style, h in [(LB_PEMKAB, 12, 'B', 6.5), (LB_DISHUB, 14, 'B', 7.5),
                                 (LB_UNIT, 11, 'B', 6.0), (LB_UNIT_ADDRESS, 8.5, '', 5.0)]:
        pdf.set_x(x_kop)
        _pdf_cell(pdf, w_kop, h, teks, size=size, style=style, align='C', border=0)
        pdf.ln(h)
    y = max(pdf.get_y(), 36) + 1.5
    pdf.set_line_width(0.8)
    pdf.line(KIRI, y, KIRI + LEBAR, y)
    pdf.set_line_width(0.2)
    pdf.line(KIRI, y + 1.2, KIRI + LEBAR, y + 1.2)

    # ---- JUDUL
    pdf.set_xy(KIRI, y + 5)
    _pdf_cell(pdf, LEBAR, 7, "LAPORAN HASIL UJI OPASITAS ASAP", size=14, style='B', align='C', border=0)
    pdf.ln(7)
    _pdf_cell(pdf, LEBAR, 5, "Kendaraan Bermotor Bermesin Diesel", size=10, align='C', border=0)
    pdf.ln(9)

    def judul_bagian(teks):
        pdf.set_fill_color(68, 113, 196)
        pdf.set_text_color(255, 255, 255)
        _pdf_cell(pdf, LEBAR, 7, teks, size=10, style='B', fill=True)
        pdf.set_text_color(0, 0, 0)
        pdf.ln(7)

    # ---- DATA KENDARAAN (tabel 4 kolom: label | nilai | label | nilai)
    judul_bagian("  DATA KENDARAAN")
    w_label, w_nilai, h = 32.0, 58.0, 7.0
    tanggal = d['waktu'].strftime('%d/%m/%Y %H:%M')
    baris = [
        ("No. Antrian", d['no_antrian'], "Tanggal Uji", tanggal),
        ("No. Registrasi", d['no_pol'], "No. Uji", d['no_uji']),
        ("Jenis Pengujian", d['jenis_pengujian'], "Jenis Kendaraan", d['jenis_kendaraan']),
        ("Merk / Tipe", f"{d['merk']} / {d['tipe']}", "Warna", d['warna']),
        ("JBB", _format_kg(d['jbb']), "Berat Kosong", _format_kg(d['berat_kosong'])),
        ("Bahan Bakar", d['bahan_bakar'], "Tahun Pembuatan", d['tahun']),
    ]
    pdf.set_fill_color(240, 240, 240)
    for l1, v1, l2, v2 in baris:
        _pdf_baris_tabel(pdf, [(w_label, l1, 'B', True), (w_nilai, v1, '', False),
                               (w_label, l2, 'B', True), (w_nilai, v2, '', False)], h_min=h)
    pdf.ln(5)

    # ---- HASIL PENGUJIAN: kiri = tiap percobaan, kanan = ringkasan
    judul_bagian("  HASIL PENGUJIAN OPASITAS")
    pdf.ln(2)
    y_tabel = pdf.get_y()
    w_no, w_val = 35.0, 45.0
    pdf.set_fill_color(240, 240, 240)
    _pdf_cell(pdf, w_no, h, "Percobaan", style='B', align='C', fill=True)
    _pdf_cell(pdf, w_val, h, "Opasitas (%)", style='B', align='C', fill=True)
    pdf.ln(h)
    for i, val in enumerate(d['list_peak'], start=1):
        _pdf_cell(pdf, w_no, h, f"Ke-{i}", align='C')
        _pdf_cell(pdf, w_val, h, f"{val:.1f}", align='C')
        pdf.ln(h)
    y_kiri = pdf.get_y()

    x_kanan, w_l, w_v = KIRI + 90, 50.0, 40.0
    batas = f"{d['batas']:.0f} %" if d['batas'] else "-"
    ringkasan = [
        ("Rata-rata Opasitas", f"{d['rata_rata']:.1f} %"),
        ("Batas Maksimum", batas),
        ("Koefisien Cahaya (k)", f"{d['k']} m-1"),
        ("Jumlah Percobaan", str(len(d['list_peak']))),
    ]
    pdf.set_xy(x_kanan, y_tabel)
    for label, nilai in ringkasan:
        pdf.set_x(x_kanan)
        _pdf_cell(pdf, w_l, h, f" {label}", style='B', fill=True)
        _pdf_cell(pdf, w_v, h, nilai, style='B', align='C')
        pdf.ln(h)
    pdf.set_y(max(y_kiri, pdf.get_y()) + 6)

    # ---- KOTAK HASIL AKHIR
    if lulus:
        pdf.set_fill_color(200, 240, 205)
        pdf.set_text_color(27, 94, 32)
    else:
        pdf.set_fill_color(255, 213, 213)
        pdf.set_text_color(183, 28, 28)
    _pdf_cell(pdf, LEBAR, 16, f"HASIL UJI : {d['hasil']}", size=20, style='B', align='C', fill=True)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(18)
    _pdf_cell(pdf, LEBAR, 4.5,
              "Batas maksimum opasitas mengacu pada Peraturan Menteri LHK No. 8 Tahun 2023, "
              "berdasarkan JBB dan tahun pembuatan kendaraan.",
              size=7.5, align='L', border=0)
    pdf.ln(12)

    # ---- TANDA TANGAN PETUGAS (kanan)
    x_ttd, w_ttd = KIRI + LEBAR - 70, 70.0
    pdf.set_x(x_ttd)
    _pdf_cell(pdf, w_ttd, 5, d['waktu'].strftime('%d/%m/%Y'), size=10, align='C', border=0)
    pdf.ln(5)
    pdf.set_x(x_ttd)
    _pdf_cell(pdf, w_ttd, 5, "Petugas Penguji,", size=10, align='C', border=0)
    pdf.ln(24)
    pdf.set_x(x_ttd)
    _pdf_cell(pdf, w_ttd, 5, d['petugas'] or "-", size=10, style='BU', align='C', border=0)
    pdf.ln(5)
    if d.get('id_petugas'):
        pdf.set_x(x_ttd)
        _pdf_cell(pdf, w_ttd, 5, f"ID: {d['id_petugas']}", size=8.5, align='C', border=0)
        pdf.ln(5)

    # ---- FOOTER (matikan auto page break supaya footer tidak terlempar ke halaman 2)
    pdf.set_auto_page_break(auto=False)
    pdf.set_y(-14)
    pdf.set_draw_color(180, 180, 180)
    pdf.line(KIRI, pdf.get_y(), KIRI + LEBAR, pdf.get_y())
    pdf.ln(1.5)
    pdf.set_text_color(120, 120, 120)
    _pdf_cell(pdf, LEBAR, 4,
              f"Dicetak oleh VIIMS - {APP_SUBTITLE} pada {d['waktu'].strftime('%d/%m/%Y %H:%M:%S')}",
              size=7.5, align='C', border=0)
    pdf.set_text_color(0, 0, 0)

    pdf.output(pdf_path)


# ---------------- Ambang batas opasitas ----------------
# Batas lulus opasitas (%) berdasarkan JBB dan tahun pembuatan kendaraan.
BATAS_JBB_RINGAN_KG = 3500

def parse_angka(teks):
    """'3500', '3500.00', '3.500 kg' -> 3500. Raise ValueError jika tidak ada angka."""
    teks = str(teks).strip()
    if re.fullmatch(r'\d{1,3}(\.\d{3})+', teks):   # titik ribuan: '12.000' -> 12000
        teks = teks.replace('.', '')
    try:
        return int(float(teks))
    except ValueError:
        digit = "".join(ch for ch in teks.split(',')[0] if ch.isdigit())
        if not digit:
            raise
        return int(digit)

def batas_opasitas(jbb, tahun):
    if jbb <= BATAS_JBB_RINGAN_KG:
        return 65.0 if tahun < 2010 else 40.0 if tahun <= 2021 else 30.0
    return 65.0 if tahun < 2010 else 40.0 if tahun <= 2021 else 35.0

def wajib_login(screen_manager):
    """True jika sudah login. Jika belum, tampilkan pesan dan buka layar Login."""
    if dt_user:
        return True
    toast("Silakan login terlebih dahulu")
    screen_manager.current = 'screen_login'
    return False


class ScreenHome(MDScreen):
    def __init__(self, **kwargs):
        super(ScreenHome, self).__init__(**kwargs)
        Clock.schedule_once(self.delayed_init, 1)
    
    def delayed_init(self, dt):
        self.ids.lb_title.text = APP_TITLE
        self.ids.lb_subtitle.text = APP_SUBTITLE        
        self.ids.img_pemkab.source = f'assets/images/{IMG_LOGO_PEMKAB}'
        self.ids.img_dishub.source = f'assets/images/{IMG_LOGO_DISHUB}'
        self.ids.lb_pemkab.text = LB_PEMKAB
        self.ids.lb_dishub.text = LB_DISHUB
        self.ids.lb_unit.text = LB_UNIT
        self.ids.lb_unit_address.text = LB_UNIT_ADDRESS

    def on_enter(self):
        Clock.schedule_interval(self.regular_update_carousel, 3)

    def on_leave(self):
        Clock.unschedule(self.regular_update_carousel)

    def regular_update_carousel(self, dt):
        try:
            self.ids.carousel.index += 1

        except Exception as e:
            toast_msg = f'Gagal Memperbaharui Tampilan Carousel'
            toast_msg = f'Error Update Carousel: {e}'
            toast(toast_msg)                

    def exec_navigate_home(self):
        try:
            self.screen_manager.current = 'screen_home'

        except Exception as e:
            toast_msg = f'Error Navigate to Home Screen: {e}'
            toast(toast_msg)        

    def exec_navigate_login(self):
        global dt_user
        try:
            if (dt_user == ""):
                self.screen_manager.current = 'screen_login'
            else:
                toast(f"Anda sudah login sebagai {dt_user}")

        except Exception as e:
            toast_msg = f'Terjadi kesalahan saat berpindah ke halaman Login'
            toast(toast_msg)
            Logger.error(f"{self.name}: {toast_msg}, {e}")  

    def exec_navigate_main(self):
        try:
            self.screen_manager.current = 'screen_main'

        except Exception as e:
            toast_msg = f'Terjadi kesalahan saat berpindah ke halaman Utama'
            toast(toast_msg)
            Logger.error(f"{self.name}: {toast_msg}, {e}")  

class ScreenLogin(MDScreen):
    def __init__(self, **kwargs):
        super(ScreenLogin, self).__init__(**kwargs)
        Clock.schedule_once(self.delayed_init, 1)
    
    def delayed_init(self, dt):
        self.ids.lb_title.text = APP_TITLE
        self.ids.lb_subtitle.text = APP_SUBTITLE  
        self.ids.img_pemkab.source = f'assets/images/{IMG_LOGO_PEMKAB}'
        self.ids.img_dishub.source = f'assets/images/{IMG_LOGO_DISHUB}'
        self.ids.lb_pemkab.text = LB_PEMKAB
        self.ids.lb_dishub.text = LB_DISHUB
        self.ids.lb_unit.text = LB_UNIT
        self.ids.lb_unit_address.text = LB_UNIT_ADDRESS

    def exec_cancel(self):
        try:
            self.ids.tx_username.text = ""
            self.ids.tx_password.text = ""    
        except Exception as e:
            toast_msg = f'error Login: {e}'

    # def exec_login(self):
    #     global mydb, db_users
    #     global dt_id_user, dt_user, dt_foto_user
    #     screen_main = self.screen_manager.get_screen('screen_main')

    #     try:
    #         screen_main.exec_reload_database()
    #         input_username = self.ids.tx_username.text
    #         input_password = self.ids.tx_password.text        
    #         dataBase_password = input_password
    #         hashed_password = hashlib.md5(dataBase_password.encode())
    #         mycursor = mydb.cursor()
    #         mycursor.execute(f"SELECT id_user, nama, username, password, image FROM {TB_USER} WHERE username = '{input_username}' and password = '{hashed_password.hexdigest()}'")
    #         myresult = mycursor.fetchone()
    #         db_users = np.array(myresult).T
            
    #         if myresult is None:
    #             toast_msg = f'Gagal Masuk, Nama Pengguna atau Password Salah'
    #             toast(toast_msg) 
    #             Logger.warning(f"{self.name}: {toast_msg}") 
    #         else:
    #             toast_msg = f'Berhasil Masuk, Selamat Datang {myresult[1]}'
    #             toast(toast_msg)
    #             Logger.info(f"{self.name}: {toast_msg}")  
    #             dt_id_user = myresult[0]
    #             dt_user = myresult[1]
    #             dt_foto_user = myresult[4]
    #             self.ids.tx_username.text = ""
    #             self.ids.tx_password.text = "" 
    #             self.screen_manager.current = 'screen_main'

    #     except Exception as e:
    #         toast_msg = f'Gagal masuk, silahkan isi nama user dan password yang sesuai'
    #         toast(toast_msg)  
    #         Logger.error(f"{self.name}: {toast_msg}, {e}")  

# ... di dalam class ScreenLogin ...

    def exec_login(self):
        if getattr(self, '_login_busy', False):
            return
        input_email = self.ids.tx_username.text.strip()
        input_password = self.ids.tx_password.text
        if not input_email or not input_password:
            toast("Isi email dan password terlebih dahulu")
            return
        TB_WEB_USER = "web_users"

        def work(db):
            cursor = db.cursor()
            try:
                # Hanya user dengan tipe_user = '2' yang boleh masuk aplikasi ini
                cursor.execute(
                    f"SELECT id_sumber, name, email, password FROM {TB_WEB_USER} WHERE email = %s AND tipe_user = '2'",
                    (input_email,))
                row = cursor.fetchone()
            finally:
                cursor.close()
            if not row:
                return None
            if not row[3]:
                # Password di database kosong: perlakukan sebagai login gagal,
                # bukan error koneksi ("Gagal terhubung ke database" menyesatkan)
                Logger.warning(f"Login: password untuk '{input_email}' kosong di database")
                return None
            # bcrypt sengaja lambat, jadi ikut dijalankan di thread latar belakang
            if bcrypt.checkpw(input_password.encode('utf-8'), row[3].encode('utf-8')):
                return (row[0], row[1])
            return None

        def done(result):
            global dt_id_user, dt_user, dt_foto_user
            self._login_busy = False
            if result is None:
                Logger.warning(f"Login: gagal untuk email '{input_email}' (email/password salah atau tipe_user bukan 2)")
                toast("maaf username dan password tidak sesuai")
                return
            dt_id_user, dt_user = result   # id_sumber disimpan sebagai 'emission_user' saat SAVE
            dt_foto_user = ""              # kolom 'image' tidak ada di web_users
            MDApp.get_running_app().sudah_login = True
            Logger.info(f"Login: berhasil sebagai '{dt_user}' (id_sumber={dt_id_user})")
            toast(f"Berhasil Masuk, Selamat Datang {dt_user}")
            self.ids.tx_username.text = ""
            self.ids.tx_password.text = ""
            self.screen_manager.current = 'screen_main'

        def failed(e):
            self._login_busy = False
            Logger.error(f"Login: gagal terhubung ke database ({e})")
            toast("Gagal terhubung ke database")

        self._login_busy = True
        toast("Memeriksa login...")
        run_db_task(work, done, failed)

    def exec_navigate_home(self):
        try:
            self.screen_manager.current = 'screen_home'

        except Exception as e:
            toast_msg = f'Gagal Berpindah ke Halaman Awal'
            toast(toast_msg)
            Logger.error(f"{self.name}: {toast_msg}, {e}")

    def exec_navigate_login(self):
        global dt_user
        try:
            if (dt_user == ""):
                self.screen_manager.current = 'screen_login'
            else:
                toast_msg = f"Anda sudah login sebagai {dt_user}"
                toast(toast_msg)
                Logger.info(f"{self.name}: {toast_msg}")  

        except Exception as e:
            toast_msg = f'Gagal Berpindah ke Halaman Login'
            toast(toast_msg)
            Logger.error(f"{self.name}: {toast_msg}, {e}")  

    def exec_navigate_main(self):
        try:
            self.screen_manager.current = 'screen_main'

        except Exception as e:
            toast_msg = f'Gagal Berpindah ke Halaman Utama'
            toast(toast_msg)
            Logger.error(f"{self.name}: {toast_msg}, {e}") 

class ScreenMain(MDScreen):   
    def __init__(self, **kwargs):
        super(ScreenMain, self).__init__(**kwargs)
        global dt_user, dt_foto_user, dt_no_antri, dt_no_pol, dt_no_uji, dt_sts_uji, dt_nama
        global dt_merk, dt_type, dt_jns_kend, dt_jbb, dt_brt_ksg, dt_bhn_bkr, dt_warna, dt_chasis, dt_no_mesin
        global dt_id_user, dt_tgl_daftar
        global dt_dash_pendaftaran, dt_dash_belum_uji, dt_dash_sudah_uji

        dt_user = dt_foto_user = dt_no_antri = dt_no_pol = dt_no_uji = dt_sts_uji = dt_nama = ""
        dt_merk = dt_type = dt_jns_kend = dt_jbb = dt_brt_ksg = dt_bhn_bkr = dt_warna = dt_chasis = dt_no_mesin = ""
        dt_id_user = 0
        dt_tgl_daftar = ""
        dt_dash_pendaftaran = dt_dash_belum_uji = dt_dash_sudah_uji = 0
        
        Clock.schedule_once(self.delayed_init, 1)

    def delayed_init(self, dt):   
        self.ids.lb_title.text = APP_TITLE
        self.ids.lb_subtitle.text = APP_SUBTITLE              
        self.ids.img_pemkab.source = f'assets/images/{IMG_LOGO_PEMKAB}'
        self.ids.img_dishub.source = f'assets/images/{IMG_LOGO_DISHUB}'
        self.ids.lb_pemkab.text = LB_PEMKAB
        self.ids.lb_dishub.text = LB_DISHUB
        self.ids.lb_unit.text = LB_UNIT
        self.ids.lb_unit_address.text = LB_UNIT_ADDRESS
        
        Clock.schedule_interval(self.regular_update_display, 1)

    def on_enter(self):
        self.exec_reload_table()

    def regular_update_display(self, dt):
        try:
            current_time = str(time.strftime("%H:%M:%S", time.localtime()))
            current_date = str(time.strftime("%d/%m/%Y", time.localtime()))
            
            # Header semua layar: jam, tanggal, operator, dan status koneksi alat.
            # Sebelumnya operator & status alat tidak pernah diperbarui di layar lain,
            # sehingga selalu tampil "Nama Operator" dan "Status : Disconnected".
            app = MDApp.get_running_app()
            if app.running and app.ser:
                comm_text, comm_color = f"Alat: {app.ser.port}", "#2CA02C"
            else:
                comm_text, comm_color = "Alat: Tidak Terhubung", "#FF2A2A"
            operator_text = f"Operator: {dt_user}" if dt_user else "Belum Login"

            for screen_name in ['screen_home', 'screen_login', 'screen_smoke_test', 'screen_Calibration']:
                try:
                    ids = self.screen_manager.get_screen(screen_name).ids
                except Exception:
                    continue
                if 'lb_time' in ids: ids.lb_time.text = current_time
                if 'lb_date' in ids: ids.lb_date.text = current_date
                if 'lb_operator' in ids: ids.lb_operator.text = operator_text
                if 'lb_comm' in ids:
                    ids.lb_comm.text = comm_text
                    ids.lb_comm.text_color = comm_color

            self.ids.lb_time.text = current_time
            self.ids.lb_date.text = current_date
            if 'lb_comm' in self.ids:
                self.ids.lb_comm.text = comm_text
                self.ids.lb_comm.text_color = comm_color
            self.ids.lb_dash_pendaftaran.text = str(dt_dash_pendaftaran)
            self.ids.lb_dash_belum_uji.text = str(dt_dash_belum_uji)
            self.ids.lb_dash_sudah_uji.text = str(dt_dash_sudah_uji)
            
            login_text = f'Login Sebagai: \n{dt_user}' if dt_user else 'Silahkan Login'
            user_image = f'https://{FTP_HOST}/ujikir/foto_user/{dt_foto_user}' if dt_user and dt_foto_user else 'assets/images/icon-login.png'

            self.ids.lb_operator.text = login_text
            self.ids.img_user.source = user_image
            self.ids.bt_logout.disabled = not dt_user

        except Exception as e:
            Logger.error(f"{self.name}: Update Display Error, {e}")

    def exec_reload_table(self):
        """Reload tabel antrian khusus Smoke (Solar). Query berjalan di thread latar belakang."""
        if getattr(self, '_reload_busy', False):
            return
        today = str(time.strftime("%Y-%m-%d", time.localtime()))

        def work(db):
            cursor = db.cursor()
            try:
                cursor.execute(f"SELECT ID, DESCRIPTION FROM {TB_MERK}")
                merk = cursor.fetchall()
                cursor.execute(f"SELECT id_warna, nama FROM {TB_WARNA}")
                warna = cursor.fetchall()

                # Hitung Dashboard khusus Smoke
                cursor.execute(f"SELECT COUNT(*) FROM {TB_DATA} WHERE DATE(tgl_daftar) = %s AND bahan_bakar = 'S'", (today,))
                pendaftaran = cursor.fetchone()[0] or 0
                cursor.execute(f"SELECT COUNT(*) FROM {TB_DATA} WHERE DATE(tgl_daftar) = %s AND bahan_bakar = 'S' AND emission_smoke_flag IN (0, 1)", (today,))
                sudah_uji = cursor.fetchone()[0] or 0

                # Hanya kendaraan SOLAR ('S') yang BELUM UJI (flag bukan 0 atau 1).
                # COALESCE: di SQL 'NULL NOT IN (0, 1)' bernilai NULL (bukan TRUE), sehingga
                # kendaraan dengan flag NULL tidak akan pernah muncul tanpa ini.
                # Kolom terakhir (tanggal daftar) dipakai untuk mengunci UPDATE saat SAVE.
                cursor.execute(f"""
                    SELECT noantrian, nopol, nouji, statusuji, merk, type, idjeniskendaraan,
                        jbb, berat_kosong, bahan_bakar, warna, th_buat, emission_smoke_flag,
                        CAST(DATE(tgl_daftar) AS CHAR)
                    FROM {TB_DATA}
                    WHERE bahan_bakar = 'S' AND COALESCE(emission_smoke_flag, 2) NOT IN (0, 1) AND DATE(tgl_daftar) = %s
                """, (today,))
                antrian = cursor.fetchall()
            finally:
                cursor.close()
            return merk, warna, pendaftaran, sudah_uji, antrian

        def done(result):
            global db_antrian, db_merk, db_warna
            global dt_dash_pendaftaran, dt_dash_belum_uji, dt_dash_sudah_uji
            self._reload_busy = False
            merk, warna, pendaftaran, sudah_uji, antrian = result
            db_merk = np.array(merk)
            db_warna = np.array(warna)
            dt_dash_pendaftaran = pendaftaran
            dt_dash_sudah_uji = sudah_uji
            dt_dash_belum_uji = pendaftaran - sudah_uji
            db_antrian = np.array(antrian).T if antrian else np.array([])
            self.render_table()

        def failed(e):
            self._reload_busy = False
            toast('Gagal memuat ulang tabel antrian')

        self._reload_busy = True
        run_db_task(work, done, failed)

    def render_table(self):
        try:
            # Render ke Layout
            layout_list = self.ids.layout_list
            layout_list.clear_widgets()
            
            if db_antrian.size == 0:
                layout_list.add_widget(MDLabel(text="Semua kendaraan solar sudah diuji.", halign="center", theme_text_color="Secondary"))
                return

            for i in range(db_antrian.shape[1]):
                # Mapping data sesuai indeks query
                merk_id = db_antrian[4, i]
                merk_row = db_merk[db_merk[:, 0] == merk_id]
                merk_text = merk_row[0, 1] if merk_row.size > 0 else '-'

                warna_id = db_antrian[10, i]
                warna_row = db_warna[db_warna[:, 0] == warna_id]
                warna_text = warna_row[0, 1] if warna_row.size > 0 else '-'

                bahan_bakar_raw = db_antrian[9, i]
                bahan_bakar_text = "Solar" if bahan_bakar_raw == 'S' else bahan_bakar_raw

                smoke_flag = db_antrian[12, i]
                smoke_stat = "BELUM UJI" if smoke_flag not in [0, 1] else f"{smoke_flag}%"

                # Tambahkan Row ke layout_list
                # PENTING: size_hint_x harus SAMA PERSIS dengan di file .kv
                layout_list.add_widget(
                    MDCard(
                        MDLabel(text=f"{db_antrian[0, i]}", halign="center", size_hint_x=0.05), # Antrian
                        MDLabel(text=f"{db_antrian[1, i]}", halign="center", size_hint_x=0.08), # No Reg
                        MDLabel(text=f"{db_antrian[2, i]}", halign="center", size_hint_x=0.10), # No Uji
                        MDLabel(text='Berkala' if db_antrian[3, i] == 'B' else 'Uji Ulang' if (db_antrian[3, i]) == 'U' else 'Baru' if (db_antrian[3, i]) == 'BR' else 'Numpang Uji' if (db_antrian[3, i]) == 'NB' else 'Mutasi', halign="center", size_hint_x= 0.05),
                        MDLabel(text=merk_text, halign="center", size_hint_x=0.08),             # Merk
                        MDLabel(text=f"{db_antrian[5, i]}", halign="center", size_hint_x=0.10), # Type
                        MDLabel(text=f"{db_antrian[6, i]}", halign="center", size_hint_x=0.12), # Jenis
                        MDLabel(text=f"{db_antrian[7, i]}", halign="center", size_hint_x=0.06), # JBB
                        MDLabel(text=f"{db_antrian[8, i]}", halign="center", size_hint_x=0.06), # Brt Ksg
                        MDLabel(text=bahan_bakar_text, halign="center", size_hint_x=0.08), # Bahan_B
                        MDLabel(text=warna_text, halign="center", size_hint_x=0.08),            # Warna
                        MDLabel(text=f"{db_antrian[11, i]}", halign="center", size_hint_x=0.05),# Thn
                        MDLabel(text=smoke_stat, halign="center", size_hint_x=0.10, theme_text_color="Error"), # SMOKE
                        
                        ripple_behavior=True,
                        on_press=self.on_antrian_row_press,
                        padding="5dp", 
                        id=f"card_antrian{i}",
                        size_hint_y=None, 
                        height=dp(45)
                    )
                )

        except Exception as e:
            toast('Gagal memuat ulang tabel antrian')
            Logger.error(f"{self.name}: Reload Table Error, {e}")

    def on_antrian_row_press(self, instance):
        """Logika klik baris antrian khusus Smoke."""
        global dt_user, dt_no_antri, dt_no_pol, dt_no_uji, dt_sts_uji, dt_merk, dt_type
        global dt_jns_kend, dt_jbb, dt_brt_ksg, dt_bhn_bkr, dt_warna, dt_thn_buat, dt_tgl_daftar

        try:
            if not dt_user:
                toast("Silakan login terlebih dahulu.")
                return

            row = int(str(instance.id).replace("card_antrian", ""))
            
            # Mapping data dari query exec_reload_table
            dt_no_antri = db_antrian[0, row]
            dt_no_pol   = db_antrian[1, row]
            dt_no_uji   = db_antrian[2, row]
            dt_sts_uji  = db_antrian[3, row]
            dt_merk     = db_antrian[4, row]
            dt_type     = db_antrian[5, row]
            dt_jns_kend = db_antrian[6, row]
            dt_jbb      = db_antrian[7, row]
            dt_brt_ksg  = db_antrian[8, row]
            dt_bhn_bkr  = db_antrian[9, row]
            dt_warna    = db_antrian[10, row]
            dt_thn_buat = db_antrian[11, row]
            dt_tgl_daftar = db_antrian[13, row]
            
            # Update data ke global App agar bisa dibaca Screensmoketest
            app = MDApp.get_running_app()
            app.dt_no_antri = str(dt_no_antri)
            app.dt_no_pol   = str(dt_no_pol)
            app.dt_no_uji   = str(dt_no_uji)
            app.dt_jbb = str(db_antrian[7, row]) 
            app.dt_thn_buat = str(db_antrian[11, row])
            
            # Pindah ke layar pengujian asap
            self.screen_manager.current = 'screen_smoke_test'

        except Exception as e:
            toast('Gagal memproses data antrian')
            Logger.error(f"{self.name}: Row Press Error, {e}")

    def exec_logout(self):
        global dt_user, dt_id_user, dt_foto_user
        dt_user = ""
        dt_id_user = 0
        dt_foto_user = ""
        MDApp.get_running_app().sudah_login = False
        self.screen_manager.current = 'screen_login'

    def exec_navigate_home(self):
        self.screen_manager.current = 'screen_home'

    def exec_navigate_login(self):
        if not dt_user:
            self.screen_manager.current = 'screen_login'
        else:
            toast(f"Anda sudah login sebagai {dt_user}")

    def exec_navigate_main(self):
        self.screen_manager.current = 'screen_main'

    def exec_navigate_calibrate(self):
        if wajib_login(self.screen_manager):
            self.screen_manager.current = 'screen_Calibration'


class Screensmoketest(MDScreen):
    opasitas_saat_ini = NumericProperty(0.0)
    suhu_saat_ini = NumericProperty(0.0)
    countdown_val = NumericProperty(0)
    status_teks = StringProperty("READY")
    hasil_akhir = StringProperty("- %")
    list_peak = ListProperty([])
    hasil_uji = StringProperty("-")
    dt_no_antri = StringProperty("-")
    dt_no_pol = StringProperty("-")
    dt_no_uji = StringProperty("-")
    dt_jbb = StringProperty("-")       # <--- TAMBAHKAN INI
    dt_thn_buat = StringProperty("-")  # <--- TAMBAHKAN INI
    batas_lulus = NumericProperty(0.0)     # 0 = belum diketahui (data JBB/tahun tidak valid)
    suhu_uji_min = NumericProperty(SUHU_UJI_MIN)
    suhu_uji_max = NumericProperty(SUHU_UJI_MAX)

    def __init__(self, **kwargs):
        super(Screensmoketest, self).__init__(**kwargs)
        # Sebelumnya tidak pernah dijadwalkan, sehingga footer layar ini tetap
        # menampilkan teks/logo bawaan (Sorong), bukan dari config.ini
        Clock.schedule_once(self.delayed_init, 1)
        self.peak_temp_val = 0.0
        self.avg_final_val = 0.0
        self.smoke_flag_val = None          # None = belum ada hasil yang valid untuk disimpan
        self.ada_data_simulasi = False      # True jika ada peak hasil mode simulasi di list_peak
        self._auto_warming_paused = False
        self._saving = False
    
    def delayed_init(self, dt):
        """Inisialisasi tampilan header/footer secara aman."""
        self._safe_update_text('lb_title', APP_TITLE)
        self._safe_update_text('lb_subtitle', APP_SUBTITLE)
        self._safe_update_source('img_pemkab', f'assets/images/{IMG_LOGO_PEMKAB}')
        self._safe_update_source('img_dishub', f'assets/images/{IMG_LOGO_DISHUB}')
        self._safe_update_text('lb_pemkab', LB_PEMKAB)
        self._safe_update_text('lb_dishub', LB_DISHUB)
        self._safe_update_text('lb_unit', LB_UNIT)
        self._safe_update_text('lb_unit_address', LB_UNIT_ADDRESS)

    def _safe_update_text(self, widget_id, text_val):
        if widget_id in self.ids: self.ids[widget_id].text = str(text_val)

    def _safe_update_source(self, widget_id, source_path):
        if widget_id in self.ids: self.ids[widget_id].source = source_path

    def on_enter(self, *args):
        self.reset_hasil()   # pastikan tidak ada hasil kendaraan sebelumnya yang terbawa
        app = MDApp.get_running_app()
        try:
            self.batas_lulus = batas_opasitas(parse_angka(app.dt_jbb), parse_angka(app.dt_thn_buat))
        except ValueError:
            self.batas_lulus = 0.0
        app.send_command("L1")
        Clock.unschedule(self.check_temp_status)
        Clock.schedule_interval(self.check_temp_status, 0.5)

    def reset_hasil(self):
        # Hasil dikosongkan lebih dulu, baru list_peak, supaya on_list_peak tidak
        # menampilkan peringatan "hitung ulang" saat layar memang sedang di-reset.
        self.batal_hasil_kalkulasi()
        self.list_peak = []
        self.peak_temp_val = 0.0
        self.ada_data_simulasi = False

    def batal_hasil_kalkulasi(self):
        """Kosongkan hasil CALCULATE (rata-rata, k, LULUS/TIDAK LULUS)."""
        self.avg_final_val = 0.0
        self.smoke_flag_val = None
        self.hasil_uji = "-"
        self.hasil_akhir = "- %"
        if 'lbl_hasil_k' in self.ids:
            self.ids.lbl_hasil_k.text = "0.00"
        if 'lbl_hasil_opasitas' in self.ids:
            self.ids.lbl_hasil_opasitas.text = "0.0 %"

    def on_list_peak(self, instance, value):
        """Daftar percobaan berubah (tambah / hapus): hasil CALCULATE lama tidak berlaku lagi.

        Tanpa ini, operator bisa CALCULATE, lalu menghapus/menambah percobaan, lalu SAVE,
        sehingga rata-rata & status yang tersimpan tidak sesuai daftar percobaan di PDF.
        """
        sudah_dihitung = self.smoke_flag_val is not None or self.hasil_uji != "-"
        self.batal_hasil_kalkulasi()
        if not value:
            self.ada_data_simulasi = False
        if sudah_dihitung:
            toast("Data percobaan berubah, tekan CALCULATE lagi sebelum SAVE")

    def _harus_ready(self, aksi):
        if self.status_teks != "READY":
            toast(f"Tidak bisa {aksi} saat {self.status_teks.rstrip('.').lower()}")
            return False
        return True

    def on_leave(self, *args):
        """Dijalankan otomatis setiap kali meninggalkan layar smoke test"""
        app = MDApp.get_running_app()
        app.send_command("L0")   # LED optik hanya perlu menyala di layar uji

        # Hentikan pengecekan suhu; kalau tidak, setiap masuk layar ini jadwalnya bertambah
        Clock.unschedule(self.check_temp_status)
        Clock.unschedule(self.stop_and_purge)
        if self.status_teks == "MEASURING...":
            self.status_teks = "READY"
        self.resume_auto_warming()

        self.reset_hasil()
        
        if 'lbl_hasil_k' in self.ids:
            self.ids.lbl_hasil_k.text = "0.00"
        if 'lbl_hasil_opasitas' in self.ids:
            self.ids.lbl_hasil_opasitas.text = "0.0 %"
            
        # 4. Hentikan semua schedule timer jika masih jalan
        Clock.unschedule(self.update_simulation_test)
        Clock.unschedule(self.update_countdown)
        
        Logger.info("SmokeScreen: Data pengujian telah dibersihkan.")

    def check_temp_status(self, dt):
        app = MDApp.get_running_app()
        cal_screen = self.manager.get_screen('screen_Calibration')

        # PERBAIKAN 1: Suhu tetap diupdate meskipun mode simulasi AKTIF
        self.suhu_saat_ini = float(app.latest_data[1])

        if not cal_screen.mode_simulasi:
            self.opasitas_saat_ini = float(app.latest_data[3])

        # Tombol START hanya aktif jika: status READY (tidak sedang ukur/purging),
        # suhu tabung 70-90 C, dan alat tidak melaporkan error.
        # Sebelumnya START tetap aktif saat MEASURING, sehingga bisa ditekan dua kali.
        siap = (self.status_teks == "READY"
                and SUHU_UJI_MIN <= self.suhu_saat_ini <= SUHU_UJI_MAX
                and not app.device_sensor_error())
        self.ids.btn_start.disabled = not siap

    @mainthread
    def update_ui(self, data):
        pass # UI sudah diupdate secara reaktif melalui properti di check_temp_status

    def start_testing_sequence(self):
        app = MDApp.get_running_app()
        cal_screen = self.manager.get_screen('screen_Calibration')
        
        self.status_teks = "MEASURING..."
        self.peak_temp_val = 0.0 # Reset Peak
        self.opasitas_saat_ini = 0.0 # Reset Realtime display

        # heater_saat_uji = on : auto warming (75-90 C) tetap berjalan selama MEASURING & PURGING.
        # heater_saat_uji = off: heater dimatikan & auto warming dijeda, lalu diaktifkan lagi
        #                        di auto_stop_fan() / saat keluar layar uji.
        if not HEATER_SAAT_UJI:
            if app.auto_temp_control:
                app.auto_temp_control = False
                self._auto_warming_paused = True
            app.send_command("SR0")
        app.send_command("F10")
        app.send_command("F20")
        
        if cal_screen.mode_simulasi:
            try:
                # Ambil target dari menu kalibrasi
                self.target_sim = float(cal_screen.ids.ent_target_dummy.text)
            except:
                self.target_sim = 24.0
            
            self.countdown_val = 5.0
            # Gunakan interval sedikit lebih lambat (0.15s) agar mata manusia bisa mengikuti perubahan angka
            Clock.unschedule(self.update_simulation_test)
            Clock.schedule_interval(self.update_simulation_test, 0.15)
        else:
            # Peak diambil dari alat (sampling 50 Hz), bukan dari tampilan yang
            # hanya di-update 2x per detik, supaya puncak asap singkat tidak terlewat.
            app.reset_opacity_peak()
            self.countdown_val = WAKTU_UKUR
            Clock.schedule_interval(self.update_countdown, 1)
            Clock.schedule_once(self.stop_and_purge, WAKTU_UKUR)

    def update_countdown(self, dt):
        if self.countdown_val > 0:
            self.countdown_val -= 1
            peak_alat = MDApp.get_running_app().opacity_peak
            self.peak_temp_val = max(self.peak_temp_val, self.opasitas_saat_ini, peak_alat)
            return True
        return False

    def stop_and_purge(self, dt):
        app = MDApp.get_running_app()

        # Hentikan semua schedule agar tidak double hitung
        Clock.unschedule(self.update_simulation_test)
        Clock.unschedule(self.update_countdown)

        if not self.manager.get_screen('screen_Calibration').mode_simulasi:
            self.peak_temp_val = max(self.peak_temp_val, app.opacity_peak)

        # Jika peak masih 0 (kasus langka), ambil nilai terakhir display
        if self.peak_temp_val <= 0:
            self.peak_temp_val = self.opasitas_saat_ini

        # Simpan ke riwayat
        if self.peak_temp_val > 0:
            self.list_peak.append(self.peak_temp_val)
            if self.manager.get_screen('screen_Calibration').mode_simulasi:
                self.ada_data_simulasi = True
            toast(f"Peak Tercatat: {self.peak_temp_val}%")
        
        self.status_teks = "PURGING..."
        app.send_command("F11")
        app.send_command("F21")
        
        # Reset display opasitas agar user tahu tes sudah selesai
        self.opasitas_saat_ini = 0.0
        
        Clock.schedule_once(self.auto_stop_fan, WAKTU_PURGING)
    
    def auto_stop_fan(self, dt):
        """Mematikan kipas secara fisik dan reset status UI"""
        app = MDApp.get_running_app()
        app.send_command("F10")
        app.send_command("F20")
        self.status_teks = "READY"
        self.resume_auto_warming()
        toast("Purging Otomatis Selesai")

    def resume_auto_warming(self):
        """Aktifkan lagi auto warming yang dijeda saat START (heater_saat_uji = off)."""
        if self._auto_warming_paused:
            self._auto_warming_paused = False
            MDApp.get_running_app().auto_temp_control = True

    def reset_to_ready(self, dt):
        app = MDApp.get_running_app()
        app.send_command("F10")
        app.send_command("F20")
        # Heater otomatis kembali standby via logika global di App
        app.auto_temp_control = True 
        self.status_teks = "READY"
        self.countdown_val = 0

    def delete_last_test(self):
        """Menghapus data pengujian terakhir jika salah"""
        if not self._harus_ready("menghapus data"):
            return
        if self.list_peak:
            self.list_peak.pop()
            toast("Data terakhir dihapus")
        else:
            toast("Riwayat sudah kosong")

    def calculate_results(self):
        """Hanya menghitung dan menampilkan hasil di layar (Tidak Simpan)"""
        if not self._harus_ready("CALCULATE"):
            return
        if not self.list_peak:
            toast("Lakukan pengujian minimal 1 kali!")
            return
            
        avg_opacity = sum(self.list_peak) / len(self.list_peak)
        self.avg_final_val = round(avg_opacity, 1) # Simpan ke variabel untuk SQL nanti
        
        # Logika Ambil JBB & Tahun untuk evaluasi status (LULUS/TIDAK)
        app = MDApp.get_running_app()
        try:
            # parse_angka: '3500.00' harus jadi 3500, bukan 350000
            limit = batas_opasitas(parse_angka(app.dt_jbb), parse_angka(app.dt_thn_buat))
            self.batas_lulus = limit

            self.hasil_uji = "LULUS" if self.avg_final_val <= limit else "TIDAK LULUS"
            self.smoke_flag_val = 1 if self.hasil_uji == "LULUS" else 0
        except Exception as e:
            # Jangan biarkan status kendaraan sebelumnya ikut tersimpan
            self.hasil_uji = "ERROR DATA"
            self.smoke_flag_val = None
            Logger.error(f"Calculate: JBB/tahun tidak valid (jbb={app.dt_jbb!r}, tahun={app.dt_thn_buat!r}), {e}")
            toast("Data JBB / tahun pembuatan kendaraan tidak valid, hasil tidak bisa disimpan")

        # Update UI Labels
        self.ids.lbl_hasil_opasitas.text = f"{self.avg_final_val} %"
        # Hitung K
        try:
            N = self.avg_final_val / 100.0
            k_val = -(1/0.29) * math.log(1 - N) if N < 1.0 else 9.99
            self.ids.lbl_hasil_k.text = f"{k_val:.2f}"
        except: self.ids.lbl_hasil_k.text = "0.00"
        
        toast("Hasil Kalkulasi Terupdate")

    def exec_save_diesel(self):
        """Menyimpan hasil ke database (di thread latar belakang)."""
        global dt_no_antri, dt_no_pol, dt_tgl_daftar, dt_id_user

        if self._saving:
            return
        if not self._harus_ready("SAVE"):
            return
        cal_screen = self.manager.get_screen('screen_Calibration')
        if cal_screen.mode_simulasi or self.ada_data_simulasi:
            toast("Hasil dari Mode Kalibrasi/Simulasi tidak boleh disimpan. Matikan mode tersebut dan ulangi pengujian.")
            return
        if self.hasil_uji not in ("LULUS", "TIDAK LULUS") or self.smoke_flag_val is None or not self.list_peak:
            toast("Tekan CALCULATE terlebih dahulu!")
            return

        waktu_simpan = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Kunci ke kendaraan yang tepat: nomor antrean saja bisa berulang di hari lain
        kunci = (str(dt_no_antri), str(dt_no_pol), str(dt_tgl_daftar))
        nilai = (self.avg_final_val, self.smoke_flag_val, dt_id_user, waktu_simpan)

        def work(db):
            cursor = db.cursor()
            try:
                cursor.execute(
                    f"SELECT COUNT(*) FROM {TB_DATA} WHERE noantrian = %s AND nopol = %s AND DATE(tgl_daftar) = %s",
                    kunci)
                jumlah = cursor.fetchone()[0]
                if jumlah != 1:
                    return jumlah   # jangan UPDATE kalau kendaraannya tidak tepat satu
                cursor.execute(f"""UPDATE {TB_DATA} SET
                                      emission_smoke_value = %s,
                                      emission_smoke_flag = %s,
                                      emission_user = %s,
                                      emission_post = %s
                                  WHERE noantrian = %s AND nopol = %s AND DATE(tgl_daftar) = %s""",
                               nilai + kunci)
                db.commit()
                return 1
            finally:
                cursor.close()

        def done(jumlah):
            self._saving = False
            if jumlah != 1:
                toast(f"Data TIDAK disimpan: ditemukan {jumlah} data kendaraan yang cocok (seharusnya 1). Hubungi admin.")
                Logger.error(f"Save: {jumlah} baris cocok untuk antrian/nopol/tanggal {kunci}, UPDATE dibatalkan")
                return
            Logger.info(f"Save: antrian={kunci[0]} nopol={kunci[1]} tgl={kunci[2]} nilai={nilai[0]} flag={nilai[1]} user={nilai[2]}")
            toast(f"Data Berhasil Disimpan oleh ID: {dt_id_user}")
            self.exec_print_pdf()
            self.exec_navigate_main()

        def failed(e):
            self._saving = False
            toast("Gagal menyimpan ke Database!")

        self._saving = True
        toast("Menyimpan data...")
        run_db_task(work, done, failed)

    def exec_print_pdf(self):
        """Cetak hasil uji opasitas asap diesel ke PDF."""
        global dt_no_antri, dt_no_pol, dt_no_uji, dt_sts_uji, dt_merk, dt_type
        global dt_jns_kend, dt_jbb, dt_brt_ksg, dt_bhn_bkr, dt_warna, dt_thn_buat
        global dt_user, dt_id_user, db_merk, db_warna

        try:
            try:
                merk_row = db_merk[db_merk[:, 0] == dt_merk]
                merk_text = merk_row[0, 1] if merk_row.size > 0 else str(dt_merk)
            except Exception:
                merk_text = str(dt_merk)

            try:
                warna_row = db_warna[db_warna[:, 0] == dt_warna]
                warna_text = warna_row[0, 1] if warna_row.size > 0 else str(dt_warna)
            except Exception:
                warna_text = str(dt_warna)

            sts_uji_map = {'B': 'Berkala', 'U': 'Uji Ulang', 'BR': 'Baru', 'NB': 'Numpang Uji'}
            data = {
                'waktu': datetime.datetime.now(),
                'no_antrian': dt_no_antri, 'no_pol': dt_no_pol, 'no_uji': dt_no_uji,
                'jenis_pengujian': sts_uji_map.get(dt_sts_uji, 'Mutasi'),
                'jenis_kendaraan': dt_jns_kend,
                'merk': merk_text, 'tipe': dt_type, 'warna': warna_text,
                'jbb': dt_jbb, 'berat_kosong': dt_brt_ksg,
                'bahan_bakar': "Solar" if dt_bhn_bkr == 'S' else dt_bhn_bkr,
                'tahun': dt_thn_buat,
                'list_peak': list(self.list_peak),
                'rata_rata': self.avg_final_val,
                'batas': self.batas_lulus,
                'k': self.ids.lbl_hasil_k.text if 'lbl_hasil_k' in self.ids else "0.00",
                'hasil': self.hasil_uji,
                'petugas': dt_user, 'id_petugas': dt_id_user,
            }

            documents_dir = os.path.join(os.environ["USERPROFILE"], "Documents")
            folder_name = f"Hasil_Uji_VIIMS_Diesel_Opacity_{time.strftime('%Y-%m-%d', time.localtime())}"
            date_folder_path = os.path.join(documents_dir, folder_name)
            os.makedirs(date_folder_path, exist_ok=True)
            pdf_path = os.path.join(date_folder_path, f"Hasil_Uji_No_{dt_no_antri}.pdf")

            buat_pdf_hasil_uji(data, pdf_path)
            toast(f"PDF tersimpan: {pdf_path}")
            os.startfile(pdf_path)
            Logger.info(f"{self.name}: PRINT_PDF_DIESEL antrian={dt_no_antri} nopol={dt_no_pol} path={pdf_path}")

        except Exception as e:
            toast_msg = 'Gagal menyimpan ke PDF'
            toast(toast_msg)
            Logger.error(f"{self.name}: {toast_msg}, {e}")

    def exec_navigate_main(self):
        self.manager.current = 'screen_main'

    def update_simulation_test(self, dt):
        self.countdown_val -= 0.15
        
        if 'lbl_timer' in self.ids:
            self.ids.lbl_timer.text = f"{max(0, self.countdown_val):.1f} s"
        
        # LOGIKA VARIASI: 
        # Kita buat rentang yang lebih lebar di awal, lalu mengecil (stabil) di akhir
        if self.countdown_val > 2.5:
            # Fase awal: Angka melonjak drastis (simulasi asap masuk pertama kali)
            multiplier = random.uniform(0.7, 1.15)
        else:
            # Fase akhir: Angka mulai stabil di sekitar target
            multiplier = random.uniform(0.92, 1.08)
            
        noise = random.uniform(-0.5, 0.5) # Noise tambahan agar angka belakang koma unik
        hasil_now = (self.target_sim * multiplier) + noise
        
        self.opasitas_saat_ini = round(hasil_now, 1)
        
        # Kunci: Selalu simpan nilai tertinggi yang pernah muncul selama 5 detik ini
        if self.opasitas_saat_ini > self.peak_temp_val:
            self.peak_temp_val = self.opasitas_saat_ini

        if self.countdown_val <= 0:
            Clock.unschedule(self.update_simulation_test)
            self.stop_and_purge(None)
            return False 
        return True


    def manual_purging_start(self):
        """Fungsi yang dipanggil saat tombol PURGING kuning ditekan"""
        app = MDApp.get_running_app()
        
        # 1. Nyalakan Kipas (Kirim perintah F11 dan F21)
        app.send_command("F11")
        app.send_command("F21")
        
        self.status_teks = "MANUAL PURGING..."
        toast(f"Purging dimulai ({WAKTU_PURGING_MANUAL:g} detik)")

        # 2. Jadwalkan untuk mati otomatis setelah WAKTU_PURGING_MANUAL detik ([pengujian] di config.ini)
        # Pastikan kita bersihkan jadwal lama jika tombol ditekan berkali-kali
        Clock.unschedule(self.auto_stop_fan)
        Clock.schedule_once(self.auto_stop_fan, WAKTU_PURGING_MANUAL)


class ScreenCalibration(MDScreen):
    mode_simulasi = BooleanProperty(False) # Status Saklar
    target_manipulasi = NumericProperty(0.0)
    perekaman_aktif = BooleanProperty(False)

    def __init__(self, **kwargs):
        super(ScreenCalibration, self).__init__(**kwargs)
        self.btn_status = {}
        self.auto_temp_control = False
        self.heater_is_on = False 
        Clock.schedule_once(self.delayed_init, 1)

    def toggle_mode_manipulasi(self, active):
        self.mode_simulasi = active
        self.perekaman_aktif = False # Reset status perekaman normal
        self.ids.btn_test_sim.text = "TEST" # Kembalikan teks tombol
        
        if active:
            toast("Mode Kalibrasi Aktif")
        else:
            toast("Kembali ke Mode Normal")


    def delayed_init(self, dt):
        self._safe_update_text('lb_title', APP_TITLE)
        self._safe_update_text('lb_subtitle', APP_SUBTITLE)
        self._safe_update_source('img_pemkab', f'assets/images/{IMG_LOGO_PEMKAB}')
        self._safe_update_source('img_dishub', f'assets/images/{IMG_LOGO_DISHUB}')
        self._safe_update_text('lb_pemkab', LB_PEMKAB)
        self._safe_update_text('lb_dishub', LB_DISHUB)
        self._safe_update_text('lb_unit', LB_UNIT)
        self._safe_update_text('lb_unit_address', LB_UNIT_ADDRESS)
        adc_t = config.get('app', 'ADC_TERANG', fallback="2786.4")
        adc_g = config.get('app', 'ADC_GELAP', fallback="2664.0")
        
        if 'ent_adc_terang' in self.ids:
            self.ids.ent_adc_terang.text = adc_t
        if 'ent_adc_gelap' in self.ids:
            self.ids.ent_adc_gelap.text = adc_g

        self.tampilkan_waktu_pengujian()
        self.build_actuator_buttons()

    def tampilkan_waktu_pengujian(self):
        self._safe_update_text('ent_waktu_ukur', f"{WAKTU_UKUR:g}")
        self._safe_update_text('ent_waktu_purging', f"{WAKTU_PURGING:g}")
        self._safe_update_text('ent_waktu_purging_manual', f"{WAKTU_PURGING_MANUAL:g}")

    def simpan_waktu_pengujian(self):
        """Tombol SIMPAN di WAKTU PENGUJIAN: validasi, simpan ke config.ini, langsung berlaku."""
        global WAKTU_UKUR, WAKTU_PURGING, WAKTU_PURGING_MANUAL
        isian = [('ent_waktu_ukur', 'waktu_ukur', 'Waktu ukur'),
                 ('ent_waktu_purging', 'waktu_purging', 'Waktu purging'),
                 ('ent_waktu_purging_manual', 'waktu_purging_manual', 'Waktu purging manual')]
        nilai = {}
        for widget_id, key, nama in isian:
            try:
                angka = float(self.ids[widget_id].text.strip().replace(',', '.'))
            except ValueError:
                toast(f"{nama} harus berupa angka")
                return
            if not WAKTU_PENGUJIAN_MIN <= angka <= WAKTU_PENGUJIAN_MAX:
                toast(f"{nama} harus {WAKTU_PENGUJIAN_MIN:g} - {WAKTU_PENGUJIAN_MAX:g} detik")
                return
            nilai[key] = angka

        try:
            if not config.has_section('pengujian'):
                config.add_section('pengujian')
            for key, angka in nilai.items():
                config.set('pengujian', key, f"{angka:g}")
            save_config()
        except Exception as e:
            toast(f"Gagal simpan config: {e}")
            return

        WAKTU_UKUR = nilai['waktu_ukur']
        WAKTU_PURGING = nilai['waktu_purging']
        WAKTU_PURGING_MANUAL = nilai['waktu_purging_manual']
        self.tampilkan_waktu_pengujian()
        Logger.info(f"Config: waktu ukur={WAKTU_UKUR:g}s, purging={WAKTU_PURGING:g}s, "
                    f"purging manual={WAKTU_PURGING_MANUAL:g}s disimpan")
        toast(f"Waktu disimpan: ukur {WAKTU_UKUR:g}s, purging {WAKTU_PURGING:g}s, "
              f"manual {WAKTU_PURGING_MANUAL:g}s")

    def _safe_update_text(self, widget_id, text_val):
        if widget_id in self.ids: self.ids[widget_id].text = str(text_val)

    def _safe_update_source(self, widget_id, source_path):
        if widget_id in self.ids: self.ids[widget_id].source = source_path

    def on_enter(self, *args):
        self.refresh_ports()
        app = MDApp.get_running_app()
        if app.auto_temp_control:
            self.ids.btn_auto_warm.md_bg_color = [1, 0.76, 0.03, 1]
            self.ids.btn_auto_warm.text = "PROSES PEMANASAN..."

    def on_leave(self, *args):
        pass

    def refresh_ports(self):
        try:
            app = MDApp.get_running_app()
            ports = [port.device for port in serial.tools.list_ports.comports()]
            saved_port = config.get('app', 'SERIAL_PORT', fallback='')
            if 'port_spinner' in self.ids:
                self.ids.port_spinner.values = ports
                if app.running and app.ser:
                    self.ids.port_spinner.text = app.ser.port   # tampilkan port yang sedang dipakai
                elif saved_port in ports:
                    self.ids.port_spinner.text = saved_port
                elif ports:
                    self.ids.port_spinner.text = ports[0]
                else:
                    self.ids.port_spinner.text = "Pilih Port"
        except Exception as e:
            Logger.error(f"{self.name}: refresh port gagal, {e}")

    def toggle_connection(self):
        app = MDApp.get_running_app()
        if not app.running:
            port = self.ids.port_spinner.text
            if port == "Pilih Port" or not port:
                toast("Pilih Port Valid!")
                return
            self.connect_port(port)
        else:
            app.close_serial()
            self.set_disconnected_ui()

    def connect_port(self, port, silent=False):
        """Sambungkan ke alat. Port yang berhasil disimpan di config untuk auto-connect."""
        app = MDApp.get_running_app()
        try:
            # Kalibrasi dikirim otomatis oleh app setelah data pertama dari alat diterima
            app.open_serial(port)
        except Exception as e:
            Logger.error(f"{self.name}: gagal connect ke {port}, {e}")
            toast(f"Gagal terhubung ke {port}: {e}")
            return False

        self.ids.btn_test_sim.disabled = False
        self.ids.btn_connect.text = "DISCONNECT"
        self.ids.btn_connect.md_bg_color = [0.87, 0.13, 0.13, 1]
        self.ids.lbl_conn_status.text = f"CONNECTED: {port}"
        self.ids.lbl_conn_status.theme_text_color = "Custom"
        self.ids.lbl_conn_status.text_color = [0.17, 0.63, 0.17, 1]
        if 'port_spinner' in self.ids:
            self.ids.port_spinner.text = port

        if config.get('app', 'SERIAL_PORT', fallback='') != port:
            try:
                config['app']['SERIAL_PORT'] = port
                save_config()
            except Exception as e:
                Logger.error(f"{self.name}: gagal simpan port ke config, {e}")
        toast(f"Alat terhubung otomatis di {port}" if silent else "Berhasil Terhubung!")
        return True

    def set_disconnected_ui(self):
        self.perekaman_aktif = False
        Clock.unschedule(self.update_average_normal)
        self.ids.btn_test_sim.disabled = True
        self.ids.btn_connect.text = "CONNECT"
        self.ids.btn_connect.md_bg_color = [0.17, 0.63, 0.17, 1] # Ganti tombol jadi Hijau

        self.ids.lbl_conn_status.text = "DISCONNECTED"
        self.ids.lbl_conn_status.theme_text_color = "Custom"
        self.ids.lbl_conn_status.text_color = [0.87, 0.13, 0.13, 1] # Merah [cite: 2026-03-09]
        self.ids.lbl_conn_status.opacity = 1.0 # Tetap 100% agar terbaca jelas [cite: 2026-03-09]

        self.ids.btn_auto_warm.md_bg_color = [0.9, 0.9, 0.9, 1]
        self.ids.btn_auto_warm.text = "AUTO WARMING UP (70°C - 90°C)"
        if "HEATER" in self.btn_status:
            self.update_btn_ui("HEATER", "OFF")

    def send(self, cmd):
        return MDApp.get_running_app().send_command(cmd)

    def jalankan_test_manipulasi(self):
        app = MDApp.get_running_app()
        
        # JIKA SEDANG PEREKAMAN (MODE NORMAL), TEKAN TEST LAGI UNTUK RESET KE REAL-TIME
        if not self.mode_simulasi and self.perekaman_aktif:
            self.perekaman_aktif = False
            Clock.unschedule(self.update_average_normal)
            toast("Kembali ke Real-time")
            return

        if self.mode_simulasi:
            # --- MODE KALIBRASI (SIMULASI TARGET) ---
            try:
                self.target_val = float(self.ids.ent_target_dummy.text)
                self.sim_duration = 0 
                self.ids.btn_test_sim.disabled = True 
                Clock.schedule_interval(self.update_random_number, 0.5)
                toast("Simulasi Kalibrasi Dimulai...")
            except ValueError:
                toast("Masukkan angka target valid!")
        else:
            # --- MODE NORMAL (RATA-RATA DATA ASLI) ---
            if not app.running:
                toast("Sambungkan alat terlebih dahulu!")
                return
                
            self.sim_duration = 0
            self.data_buffer = [] # Untuk menampung data selama 5 detik
            self.perekaman_aktif = True
            self.ids.btn_test_sim.text = "STOP / RESET" # Ubah teks tombol sementara
            self.ids.btn_test_sim.md_bg_color = [0.9, 0.1, 0.1, 1] # Merah
            
            Clock.schedule_interval(self.update_average_normal, 0.1)
            toast("Merekam data 5 detik...")

    def update_average_normal(self, dt):
        app = MDApp.get_running_app()
        self.sim_duration += 0.1
        
        # Ambil data opasitas asli dari sensor
        try:
            val_now = float(app.latest_data[3])
            self.data_buffer.append(val_now)
            
            # Tampilkan angka yang sedang berjalan agar tidak terlihat freeze
            self.ids.lbl_opasitas.text = f"{val_now:.1f}%"
            self.ids.lbl_opasitas.text_color = [0.1, 0.5, 0.9, 1] # Warna Biru (Sedang proses)
        except: pass

        if self.sim_duration >= 5.0:
            # Hitung Rata-rata setelah 5 detik
            if self.data_buffer:
                rata_rata = sum(self.data_buffer) / len(self.data_buffer)
                self.ids.lbl_opasitas.text = f"{rata_rata:.1f}%"
                self.ids.lbl_opasitas.text_color = [0.17, 0.63, 0.17, 1] # Hijau (Hasil Akhir)
                toast(f"Rata-rata 5 detik: {rata_rata:.1f}%")
            
            self.perekaman_aktif = True # Tetap True agar tekan tombol lagi bisa reset
            self.ids.btn_test_sim.text = "TEST KEMBALI"
            self.ids.btn_test_sim.md_bg_color = [0.2, 0.6, 0.2, 1] # Hijau Tua
            return False # Berhenti merekam
            
        return True

    def update_random_number(self, dt):
        self.sim_duration += 0.5
        
        # --- UBAH TOLERANSI 8% DI SINI ---
        # 0.08 artinya 8% dari target yang diinput di kotak putih
        rentang = self.target_val * 0.08
        fluktuasi = random.uniform(-rentang, rentang)
        
        hasil_display = self.target_val + fluktuasi
        
        # Update tampilan angka di tengah layar
        self.ids.lbl_opasitas.text = f"{max(0, hasil_display):.1f}%"
        self.ids.lbl_opasitas.text_color = [0.17, 0.63, 0.17, 1] # Tetap Hijau
        
        if self.sim_duration >= 5.0:
            if 'btn_test_sim' in self.ids:
                self.ids.btn_test_sim.disabled = False
            return False 
        return True

    @mainthread
    def update_ui(self, data):
        try:
            chamber_temp = float(data[1])
            
            # 1. Update Opasitas (Logika Dual Mode)
            # JANGAN update teks lbl_opasitas jika:
            # - Sedang simulasi kalibrasi (biarkan fungsi simulasi yang handle)
            # - Sedang perekaman normal (biarkan fungsi perekaman yang handle)
            if not self.mode_simulasi and not self.perekaman_aktif:
                val_opasitas = float(data[3])
                if 'lbl_opasitas' in self.ids:
                    self.ids.lbl_opasitas.text = f"{val_opasitas:.1f}%"
                    
                    # Warna indikator standar (Hitam/Default saat standby)
                    if val_opasitas > 40.0:
                        self.ids.lbl_opasitas.text_color = [1, 0.16, 0.16, 1] # Merah
                    else:
                        self.ids.lbl_opasitas.text_color = [0, 0, 0, 1] # Hitam/Normal

            # 2. Update sensor pendukung lainnya (Selalu update agar tidak terlihat freeze)
            if 'lbl_gas' in self.ids: self.ids.lbl_gas.text = f"{float(data[0]):.1f} °C"
            if 'lbl_tabung' in self.ids: self.ids.lbl_tabung.text = f"{chamber_temp:.1f} °C"
            if 'lbl_pres' in self.ids: self.ids.lbl_pres.text = data[2]
            if 'lbl_adc_raw' in self.ids: self.ids.lbl_adc_raw.text = data[4]
            
            # 3. Tampilan status heater & auto warming.
            # Kontrol heater-nya sendiri dijalankan di App.run_auto_temp_control (thread serial),
            # di sini hanya menampilkan status heater aktual yang dilaporkan alat.
            app = MDApp.get_running_app()
            if app.firmware_has_status and "HEATER" in self.btn_status:
                self.update_btn_ui("HEATER", "ON" if app.heater_is_on else "OFF")

            if app.auto_temp_control:
                if app.device_status & (ST_NTC_ERR | ST_OVERTEMP):
                    self.ids.btn_auto_warm.md_bg_color = [0.87, 0.13, 0.13, 1]
                    self.ids.btn_auto_warm.text = "HEATER DIMATIKAN ALAT - CEK SENSOR SUHU"
                elif SUHU_UJI_MIN <= chamber_temp <= SUHU_UJI_MAX:
                    self.ids.btn_auto_warm.md_bg_color = [0.17, 0.8, 0.25, 1]
                    self.ids.btn_auto_warm.text = "SUHU TERJAGA (70-90°C) - SIAP UJI"
                else:
                    self.ids.btn_auto_warm.md_bg_color = [1, 0.76, 0.03, 1]
                    self.ids.btn_auto_warm.text = "PROSES PEMANASAN..."

        except (ValueError, IndexError):
            pass

    def toggle_auto_warming(self):
        app = MDApp.get_running_app()
        if not app.running:
            toast("Sambungkan alat dulu!")
            return

        if not app.auto_temp_control:
            app.auto_temp_control = True
            app.heater_is_on = True
            # Safety Interlock
            self.send("F10"); self.send("F20"); self.send("S0"); self.send("L0")
            self.send("SR1")
            self.ids.btn_auto_warm.md_bg_color = [1, 0.76, 0.03, 1]
            self.ids.btn_auto_warm.text = "PROSES PEMANASAN..."
        else:
            app.auto_temp_control = False
            app.heater_is_on = False
            self.send("SR0")
            self.ids.btn_auto_warm.md_bg_color = [0.9, 0.9, 0.9, 1]
            self.ids.btn_auto_warm.text = "AUTO WARMING UP (70°C - 90°C)"

    def build_actuator_buttons(self):
        if 'actuator_list' not in self.ids: return
        container = self.ids.actuator_list
        container.clear_widgets()
        
        aktuators = [
            ("HEATER", "SR1", "SR0"),
            ("COOLING FAN 1", "F11", "F10"),
            ("COOLING FAN 2", "F21", "F20"),
            ("SOLENOID VALVE", "S1", "S0"),
            ("LED OPTICAL", "L1", "L0")
        ]

        for name, on_cmd, off_cmd in aktuators:
            row = MDBoxLayout(orientation="horizontal", size_hint_y=None, height=dp(38), spacing=dp(15))
            lbl = MDLabel(text=name, theme_text_color="Primary", size_hint_x=0.5, font_style="Subtitle1", bold=True)
            
            # MDFillRoundFlatButton secara default tidak punya elevation/shadow
            btn_on = MDFillRoundFlatButton(
                text="ON", 
                font_style="H5",
                theme_text_color="Custom",
                text_color=[0, 0, 0, 1], 
                md_bg_color=[0.9, 0.9, 0.9, 1],
                size_hint_x=0.85
            )
            btn_on.bind(on_release=lambda x, n=name, c=on_cmd: self.control_action(n, c, "ON"))
            
            btn_off = MDFillRoundFlatButton(
                text="OFF", 
                font_style="H5",
                theme_text_color="Custom",
                text_color=[0, 0, 0, 1], 
                md_bg_color=[0.26, 0.44, 0.76, 1],
                size_hint_x=0.85
            )
            btn_off.bind(on_release=lambda x, n=name, c=off_cmd: self.control_action(n, c, "OFF"))
            
            self.btn_status[name] = {"on": btn_on, "off": btn_off}
            row.add_widget(lbl)
            row.add_widget(btn_on)
            row.add_widget(btn_off)
            container.add_widget(row)

    def control_action(self, label, cmd, state):
        if self.send(cmd):
            # Interlock Safety Manual
            if label == "HEATER" and state == "ON":
                self.update_btn_ui("SOLENOID VALVE", "OFF")
            elif label == "SOLENOID VALVE" and state == "ON":
                self.update_btn_ui("HEATER", "OFF")
            self.update_btn_ui(label, state)

    def update_btn_ui(self, label, state):
        """Ubah warna background, teks dipatenkan hitam."""
        color_active = [0.26, 0.44, 0.76, 1]  # Biru
        color_idle = [0.9, 0.9, 0.9, 1]       # Abu-abu
        text_black = [0, 0, 0, 1]             # Hitam konstan
        
        if state == "ON":
            self.btn_status[label]["on"].md_bg_color = color_active
            self.btn_status[label]["off"].md_bg_color = color_idle
        else:
            self.btn_status[label]["on"].md_bg_color = color_idle
            self.btn_status[label]["off"].md_bg_color = color_active
            
        self.btn_status[label]["on"].text_color = text_black
        self.btn_status[label]["off"].text_color = text_black

    def _validate_cal(self, text, terang):
        """Kembalikan nilai ADC kalibrasi yang valid, atau None (dengan toast) jika tidak valid."""
        try:
            val = float(text.strip().replace(',', '.'))
        except ValueError:
            toast("Nilai ADC harus berupa angka!")
            return None
        if not (0 < val < 4095):
            toast("Nilai ADC harus di antara 0 dan 4095!")
            return None
        pasangan = config.getfloat('app', 'ADC_GELAP' if terang else 'ADC_TERANG',
                                   fallback=2664.0 if terang else 2786.4)
        adc_t, adc_g = (val, pasangan) if terang else (pasangan, val)
        if adc_t <= adc_g:
            toast(f"ADC terang ({adc_t}) harus lebih besar dari ADC gelap ({adc_g})!")
            return None
        return val

    def _save_cal(self, key, cmd, terang, label):
        val = self._validate_cal(self.ids[key].text, terang)
        if val is None:
            return
        if not self.send(f"{cmd}:{val}"):
            toast("Gagal mengirim ke alat. Pastikan alat sudah terhubung!")
            return
        try:
            config['app']['ADC_TERANG' if terang else 'ADC_GELAP'] = str(val)
            save_config()
            toast(f"{label} disimpan ke Config: {val}")
        except Exception as e:
            toast(f"Gagal simpan config: {e}")

    def update_cal_terang(self):
        self._save_cal('ent_adc_terang', 'CAL_T', True, "Baseline 0%")

    def update_cal_gelap(self):
        self._save_cal('ent_adc_gelap', 'CAL_G', False, "Baseline 100%")

    def exec_navigate_main(self):
        self.manager.current = 'screen_main'

class RootScreen(ScreenManager):
    pass

# ------------------------------------------------------------------
# Logo perusahaan (pengganti logo TRB) diambil dari database: web_sistem.logo_company (MEDIUMBLOB).
# Disimpan sebagai cache di %LOCALAPPDATA% supaya tetap tampil saat database tidak bisa diakses.
# Kalau database & cache tidak ada, pakai logo bawaan assets/images/logo-trb.png.
# ------------------------------------------------------------------
LOGO_COMPANY_DEFAULT = 'assets/images/logo-trb.png'
LOGO_COMPANY_CACHE_DIR = os.path.join(os.getenv('LOCALAPPDATA') or application_path, 'VIIMS-DieselOpacityMeter', 'logo')

def _logo_image_ext(data):
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return '.png'
    if data[:3] == b'\xff\xd8\xff':
        return '.jpg'
    return None

def get_cached_logo_company():
    """Path logo cache terbaru, atau None kalau belum ada."""
    try:
        files = [os.path.join(LOGO_COMPANY_CACHE_DIR, f) for f in os.listdir(LOGO_COMPANY_CACHE_DIR)
                 if f.startswith('logo_company_')]
        return max(files, key=os.path.getmtime) if files else None
    except OSError:
        return None

def fetch_logo_company():
    """Ambil logo dari database lalu simpan ke cache. Return path file, atau None kalau gagal/kosong."""
    conn = None
    try:
        conn = mysql.connector.connect(host=DB_HOST, user=DB_USER, password=DB_PASSWORD, database=DB_NAME, use_pure=True, connection_timeout=5)
        cursor = conn.cursor()
        cursor.execute("SELECT logo_company FROM web_sistem WHERE logo_company IS NOT NULL ORDER BY id LIMIT 1")
        row = cursor.fetchone()
        if not row or not row[0]:
            Logger.info("Logo: web_sistem.logo_company kosong, pakai logo bawaan.")
            return None
        data = bytes(row[0])
        ext = _logo_image_ext(data)
        if ext is None:
            Logger.warning("Logo: isi web_sistem.logo_company bukan PNG/JPG, diabaikan.")
            return None

        # Nama file memakai hash isi gambar: kalau logo di database diganti, path berubah
        # sehingga Kivy tidak menampilkan gambar lama dari cache-nya.
        os.makedirs(LOGO_COMPANY_CACHE_DIR, exist_ok=True)
        path = os.path.join(LOGO_COMPANY_CACHE_DIR, f"logo_company_{hashlib.md5(data).hexdigest()[:12]}{ext}")
        if not os.path.exists(path):
            tmp = path + '.tmp'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, path)
        os.utime(path, None)
        for f in os.listdir(LOGO_COMPANY_CACHE_DIR):
            old = os.path.join(LOGO_COMPANY_CACHE_DIR, f)
            if f.startswith('logo_company_') and old != path:
                try:
                    os.remove(old)
                except OSError:
                    pass
        return path
    except Exception as e:
        Logger.warning(f"Logo: gagal ambil logo dari database ({e}), pakai cache/bawaan.")
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

class DieselsmokemeterApp(MDApp):
    # Dipakai di semua file .kv: source: app.logo_company
    logo_company = StringProperty(LOGO_COMPANY_DEFAULT)
    # True setelah login berhasil. Dipakai di .kv untuk mengunci menu sebelum login.
    sudah_login = BooleanProperty(False)

    dt_no_antri = StringProperty("-")
    dt_no_pol = StringProperty("-")
    dt_no_uji = StringProperty("-")
    dt_jbb = StringProperty("-")       # <--- TAMBAHKAN INI
    dt_thn_buat = StringProperty("-")  # <--- TAMBAHKAN INI
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ser = None
        self.ser_lock = threading.Lock()
        self.running = False
        self.auto_temp_control = False
        self.heater_is_on = False
        self.latest_data = ["0", "0", "0", "0", "0"] # [suhuGas, suhuTabung, rawPres, opasitas, rataADC]
        self.device_status = 0          # bitmask ST_* dari firmware (0 untuk firmware lama)
        self.firmware_has_status = False
        self.opacity_peak = 0.0         # opasitas tertinggi sejak reset_opacity_peak()
        self.cal_pending = False        # kirim kalibrasi saat data pertama dari alat diterima
        self._last_error_bits = 0
        Window.bind(on_resize=self.on_window_resize)

    def on_start(self):
        # Sambungkan otomatis ke port alat terakhir, setelah semua layar selesai diinisialisasi
        Clock.schedule_once(self.auto_connect, 2)

    def auto_connect(self, dt):
        port = config.get('app', 'SERIAL_PORT', fallback='')
        if not port or self.running:
            return
        available = [p.device for p in serial.tools.list_ports.comports()]
        if port not in available:
            toast(f"Alat tidak terdeteksi di {port}. Sambungkan lewat menu Kalibrasi.")
            Logger.warning(f"Auto-connect: {port} tidak ditemukan, port tersedia: {available}")
            return
        self.root.get_screen('screen_Calibration').connect_port(port, silent=True)

    def on_stop(self):
        # Pastikan heater mati saat aplikasi ditutup
        self.close_serial()

    def build(self):
        global window_size_x, window_size_y
        self.theme_cls.colors = colors
        self.theme_cls.primary_palette = "Gray"
        self.theme_cls.accent_palette = "Blue"
        self.theme_cls.theme_style = "Light"
        self.icon = 'assets/images/logo-emission-app.png'

        # Tampilkan logo cache dulu (kalau ada), lalu perbarui dari database di background
        # supaya aplikasi tidak menunggu koneksi database saat dibuka.
        self.logo_company = get_cached_logo_company() or LOGO_COMPANY_DEFAULT
        threading.Thread(target=self._load_logo_company, daemon=True).start()
        Config.set('kivy', 'exit_on_escape', '1')
        window_size_y = Window.size[0]
        window_size_x = Window.size[1]
        self.set_dynamic_fonts(Window.size)

        LabelBase.register(
            name="Orbitron-Regular",
            fn_regular="assets/fonts/Orbitron-Regular.ttf")
        
        LabelBase.register(
            name="Draco",
            fn_regular="assets/fonts/Draco.otf")        

        LabelBase.register(
            name="Recharge",
            fn_regular="assets/fonts/Recharge.otf") 
        
        theme_font_styles.append('H1')
        self.theme_cls.font_styles["H1"] = [
            "Orbitron-Regular", 80, False, 0.15]       

        theme_font_styles.append('H2')
        self.theme_cls.font_styles["H2"] = [
            "Orbitron-Regular", 32, False, 0.15] 
        
        theme_font_styles.append('H4')
        self.theme_cls.font_styles["H4"] = [
            "Recharge", 30, False, 0.15] 

        theme_font_styles.append('H5')
        self.theme_cls.font_styles["H5"] = [
            "Recharge", 20, False, 0.15] 

        theme_font_styles.append('H6')
        self.theme_cls.font_styles["H6"] = [
            "Recharge", 16, False, 0.15] 

        theme_font_styles.append('Subtitle1')
        self.theme_cls.font_styles["Subtitle1"] = [
            "Recharge", 11, False, 0.15] 

        theme_font_styles.append('Body1')
        self.theme_cls.font_styles["Body1"] = [
            "Recharge", 10, False, 0.15] 
        
        theme_font_styles.append('Button')
        self.theme_cls.font_styles["Button"] = [
            "Recharge", 9, False, 0.15] 

        theme_font_styles.append('Caption')
        self.theme_cls.font_styles["Caption"] = [
            "Recharge", 8, False, 0.15]       
        
        Window.fullscreen = 'auto'
        Builder.load_file('main.kv')
        return RootScreen()

    # ---------------- Koneksi serial ke alat ----------------

    def open_serial(self, port):
        """Buka port tanpa me-reset ESP32.

        Board ESP32 dengan USB (CH340/CP2102) akan restart jika DTR/RTS aktif saat port
        dibuka. Kalau itu terjadi, perintah kalibrasi yang dikirim saat ESP32 masih
        booting akan hilang. Karena itu DTR/RTS dimatikan sebelum port dibuka, dan
        kalibrasi baru dikirim setelah data pertama dari alat diterima.
        """
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = SERIAL_BAUDRATE
        ser.timeout = 0.2
        ser.write_timeout = 1
        ser.dtr = False
        ser.rts = False
        ser.open()

        self.ser = ser
        self.latest_data = ["0", "0", "0", "0", "0"]
        self.device_status = 0
        self.firmware_has_status = False
        self._last_error_bits = 0
        self.heater_is_on = False
        self.cal_pending = True
        self.running = True
        threading.Thread(target=self.read_serial_global, args=(ser,), daemon=True).start()

    def close_serial(self):
        self.running = False
        self.auto_temp_control = False
        self.heater_is_on = False
        if self.ser:
            # Matikan heater sebelum menutup koneksi. Firmware juga mematikannya
            # sendiri setelah 5 detik tanpa komunikasi.
            self.send_command("SR0")
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.latest_data = ["0", "0", "0", "0", "0"]
        self.device_status = 0

    def send_command(self, cmd):
        with self.ser_lock:
            if self.ser and self.ser.is_open:
                try:
                    self.ser.write((cmd + "\n").encode())
                    return True
                except Exception as e:
                    Logger.error(f"Serial: gagal kirim '{cmd}', {e}")
                    return False
        return False

    def send_calibration(self):
        adc_t = config.get('app', 'ADC_TERANG', fallback="2786.4")
        adc_g = config.get('app', 'ADC_GELAP', fallback="2664.0")
        self.send_command(f"CAL_T:{adc_t}")
        self.send_command(f"CAL_G:{adc_g}")
        Logger.info(f"Serial: kalibrasi dikirim CAL_T={adc_t} CAL_G={adc_g}")

    def reset_opacity_peak(self):
        self.opacity_peak = 0.0

    def read_serial_global(self, ser):
        last_ping = 0.0
        # Thread berhenti jika koneksi ditutup atau diganti koneksi baru
        while self.running and self.ser is ser:
            try:
                now = time.monotonic()
                if now - last_ping >= PING_INTERVAL_S:
                    self.send_command("PING")
                    last_ping = now
                raw = ser.readline()   # timeout 0.2 s, tidak membebani CPU
            except (serial.SerialException, OSError, TypeError) as e:
                if self.running and self.ser is ser:
                    Logger.error(f"Serial: koneksi terputus, {e}")
                    self.on_connection_lost()
                return

            if not raw:
                continue
            line = raw.decode('utf-8', errors='ignore').strip()
            if not line:
                continue

            # Pesan info dari firmware, bukan data
            if line.startswith('#'):
                Logger.info(f"Device: {line}")
                if line.startswith('#READY'):
                    # Alat baru saja (re)start: kirim ulang kalibrasi
                    self.cal_pending = True
                continue

            data = line.split(',')
            if len(data) < 5:
                continue
            try:
                suhu_tabung = float(data[1])
                opasitas = float(data[3])
                for value in data[:5]:
                    float(value)
                if len(data) >= 7:
                    peak = float(data[5])
                    status = int(data[6])
                else:
                    peak = opasitas
                    status = 0
            except ValueError:
                continue    # baris rusak (misalnya sisa log boot ESP32)

            self.latest_data = data[:5]
            self.device_status = status
            self.firmware_has_status = len(data) >= 7
            if self.firmware_has_status:
                # Status heater diambil dari alat, bukan tebakan aplikasi, supaya tetap
                # sinkron walaupun firmware mematikan heater sendiri (overtemp/watchdog).
                self.heater_is_on = bool(status & ST_HEATER_ON)
            if peak > self.opacity_peak:
                self.opacity_peak = peak

            if self.cal_pending:
                self.cal_pending = False
                self.send_calibration()

            self.run_auto_temp_control(suhu_tabung, status)
            self.distribute_data_to_screens(self.latest_data)

    def run_auto_temp_control(self, suhu_tabung, status):
        if not self.auto_temp_control:
            return
        if status & (ST_NTC_ERR | ST_OVERTEMP):
            return  # firmware sudah mematikan heater dan akan menolak SR1
        if suhu_tabung >= TEMP_HEATER_OFF and self.heater_is_on:
            self.heater_is_on = False
            self.send_command("SR0")
        elif suhu_tabung <= TEMP_HEATER_ON and not self.heater_is_on:
            self.heater_is_on = True
            self.send_command("SR1")

    def device_sensor_error(self):
        """True jika alat melaporkan kondisi yang membuat pengujian tidak boleh dimulai."""
        return bool(self.device_status & (ST_NTC_ERR | ST_OVERTEMP | ST_CAL_ERR))

    @mainthread
    def on_connection_lost(self):
        self.close_serial()
        try:
            self.root.get_screen('screen_Calibration').set_disconnected_ui()
        except Exception as e:
            Logger.error(f"Serial: gagal update UI, {e}")
        toast("Koneksi ke alat terputus! Periksa kabel USB.")

    def notify_status_change(self):
        error_bits = self.device_status & ST_ERROR_MASK
        new_bits = error_bits & ~self._last_error_bits
        self._last_error_bits = error_bits
        if not new_bits:
            return
        messages = [msg for bit, msg in ST_ERROR_MESSAGES if new_bits & bit]
        toast("Alat: " + "; ".join(messages))
        Logger.warning(f"Device status: {self.device_status} ({', '.join(messages)})")

    @mainthread
    def distribute_data_to_screens(self, data):
        self.notify_status_change()

        # Update UI di ScreenCalibration jika sedang dibuka
        cal_screen = self.root.get_screen('screen_Calibration')
        if self.root.current == 'screen_Calibration':
            cal_screen.update_ui(data)
        
        # Update UI di Screensmoketest jika sedang dibuka
        smoke_screen = self.root.get_screen('screen_smoke_test')
        if self.root.current == 'screen_smoke_test':
            smoke_screen.update_ui(data)

    def _load_logo_company(self):
        path = fetch_logo_company()
        if path:
            Clock.schedule_once(lambda dt: setattr(self, 'logo_company', path))

    def on_window_resize(self, window, width, height):
        Logger.info(f"Window size: {width}x{height}")
        self.set_dynamic_fonts((width, height))
        self.refresh_all_fonts()

    def refresh_all_fonts(self):
        if hasattr(self, 'root') and hasattr(self.root, 'screens'):
            for screen in self.root.screens:
                self.refresh_fonts(screen)

    def refresh_fonts(self, widget):
        from kivymd.uix.label import MDLabel
        if isinstance(widget, MDLabel):
            original_style = widget.font_style
            temp_style = "Body1" if original_style != "Body1" else "H6"
            widget.font_style = temp_style
            widget.font_style = original_style
        if hasattr(widget, 'children'):
            for child in widget.children:
                self.refresh_fonts(child)

    def set_dynamic_fonts(self, size):
        # Ukuran font (sp) mengikuti ukuran layar dalam dp, sama seperti elemen lain, supaya
        # perbandingan teks dan kotak tetap sama di semua laptop. Di layar desain 1440x900 dp
        # hasilnya 0.75, sama seperti sebelumnya.
        from kivy.metrics import Metrics
        lebar_dp = Window.width / Metrics.density
        tinggi_dp = Window.height / Metrics.density
        font_size_l = np.array([64, 32, 30, 20, 16, 11, 10, 9, 8])
        scale = min(lebar_dp / 1920, tinggi_dp / 1200)
        font_size = np.round(font_size_l * scale, 0)
        Logger.info(f"Font resized: {font_size_l} to {font_size}")
        self.theme_cls.font_styles["H1"] = [
            "Orbitron-Regular", font_size[0], False, 0.15]
        self.theme_cls.font_styles["H2"] = [
            "Orbitron-Regular", font_size[1], False, 0.15]
        self.theme_cls.font_styles["H4"] = [
            "Recharge", font_size[2], False, 0.15]
        self.theme_cls.font_styles["H5"] = [
            "Recharge", font_size[3], False, 0.15]
        self.theme_cls.font_styles["H6"] = [
            "Recharge", font_size[4], False, 0.15]
        self.theme_cls.font_styles["Subtitle1"] = [
            "Recharge", font_size[5], False, 0.15]
        self.theme_cls.font_styles["Body1"] = [
            "Recharge", font_size[6], False, 0.15]
        self.theme_cls.font_styles["Button"] = [
            "Recharge", font_size[7], False, 0.15]
        self.theme_cls.font_styles["Caption"] = [
            "Recharge", font_size[8], False, 0.15]       

        if hasattr(self, 'root'):
            self.refresh_fonts(self.root)

if __name__ == '__main__':
    DieselsmokemeterApp().run()
