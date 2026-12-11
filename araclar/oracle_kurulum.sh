#!/bin/bash
# Oracle Cloud ücretsiz sunucusu (Frankfurt) için tek seferlik kurulum: GitHub self-hosted runner (etiket: oracle, binance)
# + Python sanal ortamı. Sunucu oluşturulurken "cloud-init" ile çalışır. Kullanım: bash oracle_kurulum.sh <RUNNER_TOKEN>
# Runner yalnız "runs-on: [self-hosted, oracle]" yazan işleri alır (bugün yalnız Binance aynalaması). Gizli bilgi içermez.
# Sıra önemli: kayıt anahtarı 1 saat geçerli olduğundan runner kaydı (config.sh) uzun süren pip kurulumundan ÖNCE yapılır;
# servis ise Python ortamı hazır olunca en sonda başlatılır (kuyruktaki iş eksik ortamda başlamasın).
set -eux
TOKEN="$1"
REPO="https://github.com/erhankatkay-glitch/bist-rapor"
export DEBIAN_FRONTEND=noninteractive
# 1 GB RAM'li küçük makinede kurulum yarıda kalmasın: 2 GB takas alanı
if [ ! -f /swapfile ]; then fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi
if command -v apt-get >/dev/null; then          # Ubuntu
  apt-get update -y
  apt-get install -y git curl jq python3 python3-venv python3-pip libicu-dev
  PY=python3
else                                            # Oracle Linux (dnf): Python 3.12 varsa o
  dnf install -y git curl jq libicu tar gzip
  dnf install -y python3.12 python3.12-pip >/dev/null 2>&1 && PY=python3.12 || { dnf install -y python3 python3-pip; PY=python3; }
fi
id runner >/dev/null 2>&1 || useradd -m -s /bin/bash runner
# 1) Runner'ı indir ve hemen kaydet (anahtar süresi dolmadan)
ARCH=$(uname -m); case "$ARCH" in aarch64|arm64) RA=arm64 ;; *) RA=x64 ;; esac
VER=$(curl -s https://api.github.com/repos/actions/runner/releases/latest | jq -r .tag_name | tr -d v)
mkdir -p /home/runner/actions-runner && cd /home/runner/actions-runner
curl -sL -o r.tgz "https://github.com/actions/runner/releases/download/v${VER}/actions-runner-linux-${RA}-${VER}.tar.gz"
tar xzf r.tgz && rm r.tgz && chown -R runner:runner /home/runner/actions-runner
./bin/installdependencies.sh || true
sudo -u runner ./config.sh --url "$REPO" --token "$TOKEN" --name oracle-frankfurt --labels oracle,binance --unattended --replace
# 2) Python ortamı (uzun sürer)
sudo -u runner $PY -m venv /home/runner/kk-venv
sudo -u runner /home/runner/kk-venv/bin/pip install -q --upgrade pip
sudo -u runner /home/runner/kk-venv/bin/pip install -q requests cryptography pandas numpy matplotlib pillow reportlab
# 3) Servisi başlat
cd /home/runner/actions-runner
./svc.sh install runner
./svc.sh start
echo "KURULUM TAMAM $(date)" > /home/runner/kurulum_tamam.txt
