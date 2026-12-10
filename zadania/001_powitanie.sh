# Pierwsze zadanie od Claude: powitanie + podstawowe informacje o telefonie
termux-toast "Claude: zdalne sterowanie dziala!"
termux-vibrate -d 300
echo "== Bateria =="; termux-battery-status
echo "== System =="; uname -a; getprop ro.product.model 2>/dev/null; getprop ro.build.version.release 2>/dev/null
echo "== Miejsce =="; df -h /storage/emulated/0 | tail -1
echo "== Termux =="; python --version; git --version
