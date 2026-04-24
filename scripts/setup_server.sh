#!/bin/bash
set -e

sudo timedatectl set-timezone Asia/Kolkata
sudo apt update
sudo apt install python3-pip python3-venv git screen -y

cd /root/algo
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "Server setup complete."
