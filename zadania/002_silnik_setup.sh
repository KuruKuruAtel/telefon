#!/data/data/com.termux/files/usr/bin/bash
# Instalacja i diagnostyka wirtualnego silnika
echo "== instalacja pulseaudio + numpy =="
pkg install -y pulseaudio python-numpy 2>&1 | tail -6
mkdir -p ~/.config ~/.cache
[ -f ~/.config/silnik_profil ] || echo rajdowka > ~/.config/silnik_profil
echo "profil: $(cat ~/.config/silnik_profil)"
echo "== pacat =="; command -v pacat >/dev/null && echo "pacat: OK" || echo "pacat: BRAK"
echo "== numpy =="; python -c "import numpy; print('numpy', numpy.__version__)" 2>&1
echo "== lista sensorow (nazwy do akcelerometru) =="
timeout 8 termux-sensor -l 2>&1 | grep -i -E "accel|linear|gyro" | head -20
echo "== koniec setupu =="
