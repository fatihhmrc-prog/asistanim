#!/bin/bash
set -e
sudo apt-get update -y && sudo apt-get install -y xfce4 xfce4-goodies xrdp dbus-x11
sudo systemctl enable --now xrdp
echo "xfce4-session" > ~/.xsession
echo "ubuntu:Asistan2026!" | sudo chpasswd
mkdir -p ~/Desktop/AsistanDosyalari
echo "TAMAM"
