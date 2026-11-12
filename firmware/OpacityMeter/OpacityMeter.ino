/*
 * OPABOX - Diesel Smoke Opacity Meter Firmware v2.0 (ESP32, kabel serial USB)
 *
 * PROTOKOL (115200 baud, setiap baris diakhiri '\n')
 * -------------------------------------------------
 * Data dari alat, dikirim setiap 200 ms:
 *   suhuGas,suhuTabung,rawPres,opasitas,adcHalus,opasitasPeak,status
 *     - opasitasPeak : nilai opasitas tertinggi sejak baris data sebelumnya
 *                      (sampling 50 Hz, jadi puncak asap singkat tidak hilang)
 *     - status       : bitmask, lihat ST_* di bawah
 *
 * Pesan info dari alat selalu diawali '#', contoh: "#READY ...", "#OK SR1", "#ERR ...".
 *
 * Perintah dari PC:
 *   PING            : tanda PC masih terhubung (kirim minimal 1x per detik)
 *   CAL_T:<adc>     : ADC kondisi terang (opasitas 0%)
 *   CAL_G:<adc>     : ADC kondisi gelap (opasitas 100%)
 *   SR1 / SR0       : heater ON / OFF (ON otomatis mematikan solenoid)
 *   S1  / S0        : solenoid ON / OFF (ON otomatis mematikan heater)
 *   F11 / F10       : kipas 1 ON / OFF
 *   F21 / F20       : kipas 2 ON / OFF
 *   L1  / L0        : LED optik ON / OFF
 *
 * PENGAMAN
 *   - Heater dimatikan paksa jika suhu tabung >= 95 C (aktif lagi hanya lewat
 *     perintah SR1 setelah suhu turun < 85 C).
 *   - Heater dimatikan paksa jika sensor NTC error (putus / short).
 *   - Heater & solenoid dimatikan jika tidak ada perintah/PING dari PC selama 5 detik
 *     (kabel dicabut, aplikasi ditutup, PC hang).
 *   - Tidak ada pembacaan sensor yang menunggu tanpa batas waktu.
 *   - Loop watchdog: jika firmware macet > 5 detik, ESP32 restart dan semua output OFF.
 */

#include <Arduino.h>
#include <Preferences.h>
#include <math.h>
#include <stdlib.h>
#include "max6675.h"

// ================= KONFIGURASI PIN =================
const int pinOpasitas = 32;   // ADC1
const int pinNTC      = 34;   // ADC1
const int pinRelayLED = 14;
const int pinHeater   = 25;   // MOSFET High Trigger
const int pinKipas1   = 27;
const int pinKipas2   = 26;   // Relay IN3. Dipindah dari GPIO 12 (strapping pin, relay tidak merespons)
const int pinSolenoid = 13;
const int pinPresOUT  = 4;
const int pinPresSCK  = 2;    // Catatan: strapping pin ESP32
const int pinTcSCK    = 18;
const int pinTcCS     = 5;
const int pinTcSO     = 19;

// ================= KONFIGURASI UMUM =================
const unsigned long SERIAL_BAUD = 115200;
const int   PWM_HEATER          = 100;    // Batas aman untuk adaptor 3.7A (0-255)

// Pengaman suhu tabung
const float TEMP_CUTOFF_C       = 95.0;   // heater dimatikan paksa
const float TEMP_RESUME_C       = 85.0;   // flag overtemp hilang di bawah suhu ini
const float TEMP_VALID_MIN_C    = -10.0;  // di luar rentang ini dianggap sensor error
const float TEMP_VALID_MAX_C    = 150.0;

// Watchdog komunikasi
const unsigned long COMM_TIMEOUT_MS = 5000;

// Jadwal tugas (ms)
const unsigned long PERIODE_OPASITAS_MS = 20;   // sampling opasitas 50 Hz
const unsigned long PERIODE_NTC_MS      = 250;
const unsigned long PERIODE_TC_MS       = 300;  // MAX6675 butuh >= 220 ms per konversi
const unsigned long PERIODE_KIRIM_MS    = 200;  // kirim data 5x per detik
const unsigned long PRES_TIMEOUT_MS     = 1000; // HX710 normalnya siap tiap ~100 ms

// Filter opasitas (EMA). Konstanta waktu 0.5 s ~ setara respons firmware lama.
// Perkecil agar lebih responsif (lebih noise), perbesar agar lebih halus.
const float FILTER_TAU_S = 0.5;
const float FILTER_ALPHA = (PERIODE_OPASITAS_MS / 1000.0) / (FILTER_TAU_S + PERIODE_OPASITAS_MS / 1000.0);
const int   SAMPEL_OPASITAS = 16;

// Kalibrasi
const float CAL_DEFAULT_TERANG = 2786.4;
const float CAL_DEFAULT_GELAP  = 2664.0;
const float CAL_MIN_SPAN       = 5.0;     // selisih terang-gelap minimum yang masuk akal

// NTC 4.7k (NTC di sisi GND, resistor seri di sisi 3.3V)
// 1 = pakai analogReadMilliVolts() (terkalibrasi pabrik, lebih akurat di tegangan rendah).
// 0 = rumus lama berbasis nilai ADC mentah. Jika suhu terbaca berbeda jauh dari
//     termometer pembanding, coba ganti ke 0 lalu bandingkan lagi.
#define NTC_PAKAI_MILLIVOLT 1
const float NTC_VCC_MV          = 3300.0;
const float SERIES_RESISTOR     = 4700.0;
const float NOMINAL_RESISTANCE  = 4700.0;
const float NOMINAL_TEMPERATURE = 25.0;
const float B_COEFFICIENT       = 3950.0;
const int   SAMPEL_NTC          = 16;

// ================= BIT STATUS =================
const uint16_t ST_NTC_ERR    = 0x01;  // sensor suhu tabung error
const uint16_t ST_TC_ERR     = 0x02;  // thermocouple suhu gas error
const uint16_t ST_PRES_ERR   = 0x04;  // sensor tekanan tidak merespons
const uint16_t ST_OVERTEMP   = 0x08;  // suhu tabung terlalu tinggi
const uint16_t ST_COMM_LOST  = 0x10;  // tidak ada perintah dari PC > 5 detik
const uint16_t ST_CAL_ERR    = 0x20;  // nilai kalibrasi tidak valid
const uint16_t ST_HEATER_ON  = 0x40;  // status heater aktual
const uint16_t ST_SOLENOID_ON= 0x80;  // status solenoid aktual

// ================= STATE =================
MAX6675 thermo(pinTcSCK, pinTcCS, pinTcSO);
Preferences prefs;

float adcTerang = CAL_DEFAULT_TERANG;
float adcGelap  = CAL_DEFAULT_GELAP;

float adcHalus = 0.0;
bool  adcHalusSiap = false;
float opasitas = 0.0;
float opasitasPeak = 0.0;

float suhuGas = 0.0;
float suhuTabung = 0.0;
long  rawPres = 0;

bool heaterOn = false;
bool solenoidOn = false;

bool ntcError = false;
bool tcError = false;
bool presError = false;
bool overTemp = false;
bool commLost = false;

unsigned long tOpasitas = 0, tNtc = 0, tTc = 0, tKirim = 0;
unsigned long tPresTerakhir = 0;
unsigned long tPerintahTerakhir = 0;

char rxBuf[48];
size_t rxLen = 0;
bool rxOverflow = false;

// ================= AKTUATOR =================
void heaterOff() {
  analogWrite(pinHeater, 0);
  heaterOn = false;
}

void solenoidOff() {
  digitalWrite(pinSolenoid, LOW);
  solenoidOn = false;
}

// Interlock: heater ON -> solenoid OFF. Ditolak jika kondisi tidak aman.
bool heaterOnAman() {
  if (ntcError) { Serial.println("#ERR SR1 sensor suhu tabung error"); return false; }
  if (overTemp) { Serial.println("#ERR SR1 suhu tabung terlalu tinggi"); return false; }
  solenoidOff();
  analogWrite(pinHeater, PWM_HEATER);
  heaterOn = true;
  return true;
}

// Interlock: solenoid ON -> heater OFF.
void solenoidOnAman() {
  heaterOff();
  digitalWrite(pinSolenoid, HIGH);
  solenoidOn = true;
}

// ================= KALIBRASI =================
bool kalibrasiValid() {
  return (adcTerang - adcGelap) >= CAL_MIN_SPAN;
}

// Parse angka secara ketat. toFloat() mengembalikan 0 untuk teks tidak valid,
// sehingga salah ketik bisa diam-diam menjadi kalibrasi 0.
bool parseAngka(const char* teks, float &hasil) {
  if (teks == nullptr || *teks == '\0') return false;
  char* akhir = nullptr;
  float v = strtof(teks, &akhir);
  if (akhir == teks || *akhir != '\0' || isnan(v) || isinf(v)) return false;
  hasil = v;
  return true;
}

void simpanKalibrasi(const char* kunci, float nilai) {
  // Hanya tulis flash jika nilainya berubah, supaya flash tidak cepat aus.
  if (fabsf(prefs.getFloat(kunci, NAN) - nilai) > 0.05 || isnan(prefs.getFloat(kunci, NAN))) {
    prefs.putFloat(kunci, nilai);
  }
}

void setKalibrasi(const char* cmd, const char* angka, bool terang) {
  float v;
  if (!parseAngka(angka, v) || v <= 0.0 || v >= 4095.0) {
    Serial.print("#ERR "); Serial.print(cmd); Serial.println(" nilai tidak valid");
    return;
  }
  if (terang) { adcTerang = v; simpanKalibrasi("terang", v); }
  else        { adcGelap  = v; simpanKalibrasi("gelap", v); }

  Serial.print("#OK "); Serial.print(cmd); Serial.print(" "); Serial.println(v, 1);
  if (!kalibrasiValid()) {
    Serial.println("#WARN kalibrasi belum valid: ADC terang harus lebih besar dari ADC gelap");
  }
}

// ================= PERINTAH =================
void prosesPerintah(char* cmd) {
  // Buang spasi di awal dan akhir
  while (*cmd == ' ' || *cmd == '\t') cmd++;
  size_t n = strlen(cmd);
  while (n > 0 && (cmd[n - 1] == ' ' || cmd[n - 1] == '\t')) cmd[--n] = '\0';
  if (n == 0) return;

  tPerintahTerakhir = millis();
  if (commLost) {
    commLost = false;
    Serial.println("#INFO komunikasi dengan PC pulih");
  }

  if (strcmp(cmd, "PING") == 0) return;

  if (strncmp(cmd, "CAL_T:", 6) == 0) { setKalibrasi("CAL_T", cmd + 6, true);  return; }
  if (strncmp(cmd, "CAL_G:", 6) == 0) { setKalibrasi("CAL_G", cmd + 6, false); return; }

  if      (strcmp(cmd, "SR1") == 0) { if (!heaterOnAman()) return; }
  else if (strcmp(cmd, "SR0") == 0) { heaterOff(); }
  else if (strcmp(cmd, "S1")  == 0) { solenoidOnAman(); }
  else if (strcmp(cmd, "S0")  == 0) { solenoidOff(); }
  else if (strcmp(cmd, "F11") == 0) { digitalWrite(pinKipas1, HIGH); }
  else if (strcmp(cmd, "F10") == 0) { digitalWrite(pinKipas1, LOW); }
  else if (strcmp(cmd, "F21") == 0) { digitalWrite(pinKipas2, HIGH); }
  else if (strcmp(cmd, "F20") == 0) { digitalWrite(pinKipas2, LOW); }
  else if (strcmp(cmd, "L1")  == 0) { digitalWrite(pinRelayLED, HIGH); }
  else if (strcmp(cmd, "L0")  == 0) { digitalWrite(pinRelayLED, LOW); }
  else {
    Serial.print("#ERR perintah tidak dikenal: "); Serial.println(cmd);
    return;
  }
  Serial.print("#OK "); Serial.println(cmd);
}

// Baca SEMUA perintah yang sudah masuk tanpa memblokir loop.
void bacaSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (!rxOverflow && rxLen > 0) {
        rxBuf[rxLen] = '\0';
        prosesPerintah(rxBuf);
      }
      rxLen = 0;
      rxOverflow = false;
    } else if (rxLen < sizeof(rxBuf) - 1) {
      rxBuf[rxLen++] = c;
    } else {
      rxOverflow = true;  // baris terlalu panjang, abaikan sampai newline
    }
  }
}

// ================= SENSOR =================
void sampleOpasitas() {
  long sum = 0;
  for (int i = 0; i < SAMPEL_OPASITAS; i++) sum += analogRead(pinOpasitas);
  float rata = sum / (float)SAMPEL_OPASITAS;

  if (!adcHalusSiap) {          // inisialisasi dari pembacaan pertama, bukan dari kalibrasi
    adcHalus = rata;
    adcHalusSiap = true;
  } else {
    adcHalus += FILTER_ALPHA * (rata - adcHalus);
  }

  if (kalibrasiValid()) {
    opasitas = ((adcTerang - adcHalus) / (adcTerang - adcGelap)) * 100.0;
    opasitas = constrain(opasitas, 0.0, 100.0);
  } else {
    opasitas = 0.0;             // hindari pembagian nol / nilai negatif
  }

  if (opasitas > opasitasPeak) opasitasPeak = opasitas;
}

// Mengembalikan NAN jika sensor error.
float bacaSuhuNTC() {
#if NTC_PAKAI_MILLIVOLT
  long sumMv = 0;
  for (int i = 0; i < SAMPEL_NTC; i++) sumMv += analogReadMilliVolts(pinNTC);
  float mv = sumMv / (float)SAMPEL_NTC;
  if (mv < 20.0 || mv > NTC_VCC_MV - 20.0) return NAN;   // short / putus
  float resistance = SERIES_RESISTOR * mv / (NTC_VCC_MV - mv);
#else
  long sum = 0;
  for (int i = 0; i < SAMPEL_NTC; i++) sum += analogRead(pinNTC);
  float val = sum / (float)SAMPEL_NTC;
  if (val < 5.0 || val > 4090.0) return NAN;             // short / putus
  float resistance = SERIES_RESISTOR / (4095.0 / val - 1.0);
#endif
  float steinhart = logf(resistance / NOMINAL_RESISTANCE) / B_COEFFICIENT;
  steinhart += 1.0 / (NOMINAL_TEMPERATURE + 273.15);
  float suhu = 1.0 / steinhart - 273.15;
  if (isnan(suhu) || suhu < TEMP_VALID_MIN_C || suhu > TEMP_VALID_MAX_C) return NAN;
  return suhu;
}

void updateSuhuTabung() {
  float t = bacaSuhuNTC();

  if (isnan(t)) {
    if (!ntcError) Serial.println("#ERR sensor suhu tabung (NTC) error, heater dimatikan");
    ntcError = true;
    heaterOff();
    return;
  }
  if (ntcError) Serial.println("#INFO sensor suhu tabung normal kembali");
  ntcError = false;
  suhuTabung = t;

  if (suhuTabung >= TEMP_CUTOFF_C) {
    if (!overTemp) Serial.println("#ERR suhu tabung terlalu tinggi, heater dimatikan paksa");
    overTemp = true;
    heaterOff();
  } else if (overTemp && suhuTabung < TEMP_RESUME_C) {
    overTemp = false;
    Serial.println("#INFO suhu tabung sudah turun, heater boleh dinyalakan lagi");
  }
}

void updateSuhuGas() {
  float t = thermo.readCelsius();
  if (isnan(t) || t < -10.0 || t > 1000.0) {
    tcError = true;
    return;                      // nilai terakhir yang valid tetap dikirim
  }
  tcError = false;
  suhuGas = t;
}

// HX710: hanya dibaca saat data siap (OUT = LOW), jadi tidak pernah menunggu.
void updateTekanan(unsigned long now) {
  if (digitalRead(pinPresOUT) == LOW) {
    long value = 0;
    for (int i = 0; i < 24; i++) {
      digitalWrite(pinPresSCK, HIGH);
      value = value << 1;
      digitalWrite(pinPresSCK, LOW);
      if (digitalRead(pinPresOUT)) value++;
    }
    digitalWrite(pinPresSCK, HIGH);
    digitalWrite(pinPresSCK, LOW);
    rawPres = value ^ 0x800000;
    tPresTerakhir = now;
    presError = false;
  } else if (now - tPresTerakhir > PRES_TIMEOUT_MS) {
    presError = true;
  }
}

// ================= WATCHDOG KOMUNIKASI =================
void cekKomunikasi(unsigned long now) {
  if (!commLost && now - tPerintahTerakhir > COMM_TIMEOUT_MS) {
    commLost = true;
    if (heaterOn || solenoidOn) {
      Serial.println("#WARN tidak ada komunikasi dari PC, heater dan solenoid dimatikan");
    }
    heaterOff();
    solenoidOff();
  }
}

// ================= KIRIM DATA =================
uint16_t statusBits() {
  uint16_t s = 0;
  if (ntcError)          s |= ST_NTC_ERR;
  if (tcError)           s |= ST_TC_ERR;
  if (presError)         s |= ST_PRES_ERR;
  if (overTemp)          s |= ST_OVERTEMP;
  if (commLost)          s |= ST_COMM_LOST;
  if (!kalibrasiValid()) s |= ST_CAL_ERR;
  if (heaterOn)          s |= ST_HEATER_ON;
  if (solenoidOn)        s |= ST_SOLENOID_ON;
  return s;
}

void kirimData() {
  char buf[96];
  snprintf(buf, sizeof(buf), "%.1f,%.1f,%ld,%.1f,%.1f,%.1f,%u",
           suhuGas, suhuTabung, rawPres, opasitas, adcHalus, opasitasPeak,
           (unsigned)statusBits());
  Serial.println(buf);
  opasitasPeak = opasitas;   // mulai jendela peak baru
}

// ================= SETUP & LOOP =================
void setup() {
  // Matikan semua output SEBELUM hal lain.
  pinMode(pinRelayLED, OUTPUT); digitalWrite(pinRelayLED, LOW);
  pinMode(pinHeater,   OUTPUT); analogWrite(pinHeater, 0);
  pinMode(pinKipas1,   OUTPUT); digitalWrite(pinKipas1, LOW);
  pinMode(pinKipas2,   OUTPUT); digitalWrite(pinKipas2, LOW);
  pinMode(pinSolenoid, OUTPUT); digitalWrite(pinSolenoid, LOW);
  pinMode(pinPresOUT,  INPUT);
  pinMode(pinPresSCK,  OUTPUT); digitalWrite(pinPresSCK, LOW);

  Serial.begin(SERIAL_BAUD);
  analogSetAttenuation(ADC_11db);

  // Kalibrasi terakhir disimpan di flash (NVS), jadi tetap benar setelah restart.
  prefs.begin("opabox", false);
  adcTerang = prefs.getFloat("terang", CAL_DEFAULT_TERANG);
  adcGelap  = prefs.getFloat("gelap",  CAL_DEFAULT_GELAP);

  unsigned long now = millis();
  tPerintahTerakhir = now;
  tPresTerakhir = now;

  enableLoopWDT();   // ESP32 restart otomatis jika loop() macet > ~5 detik

  Serial.println();
  Serial.print("#READY OPABOX v2.0 CAL_T=");
  Serial.print(adcTerang, 1);
  Serial.print(" CAL_G=");
  Serial.println(adcGelap, 1);
}

void loop() {
  unsigned long now = millis();

  bacaSerial();
  cekKomunikasi(now);
  updateTekanan(now);

  if (now - tOpasitas >= PERIODE_OPASITAS_MS) { tOpasitas = now; sampleOpasitas(); }
  if (now - tNtc      >= PERIODE_NTC_MS)      { tNtc = now;      updateSuhuTabung(); }
  if (now - tTc       >= PERIODE_TC_MS)       { tTc = now;       updateSuhuGas(); }
  if (now - tKirim    >= PERIODE_KIRIM_MS)    { tKirim = now;    kirimData(); }

  delay(1);
}
