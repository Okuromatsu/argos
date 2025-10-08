#!/bin/sh

set -e

SERVICE_NAME="argos-agent"
INSTALL_DIR="/opt/argos"
SCRIPT_NAME="argos-agent"
IPCONF_NAME="iplist.conf"
RULECONF_NAME="argos-rules.json"
SCRIPT_SOURCE="$(pwd)/${SCRIPT_NAME}"
IPCONF_SOURCE="$(pwd)/${IPCONF_NAME}"
RULECONF_SOURCE="$(pwd)/${RULECONF_NAME}"
IPLIST_FILE="$INSTALL_DIR/iplist.conf"
PYTHON_PATH=$(which python3)

echo "[+] Installation des dépendances..."
apt update
apt install -y tcpdump python3 python3-pip

echo "[+] Déploiement dans $INSTALL_DIR ..."
mkdir -p "$INSTALL_DIR"
mv "$SCRIPT_SOURCE" "$INSTALL_DIR/"
chmod 700 "$INSTALL_DIR/$SCRIPT_NAME"
mv "$IPCONF_SOURCE" "$INSTALL_DIR/"
chmod 600 "$INSTALL_DIR/$IPCONF_NAME"
mv "$RULECONF_SOURCE" "$INSTALL_DIR/"
chmod 600 "$INSTALL_DIR/$RULECONF_NAME"

# Vérification si systemctl est disponible
if command -v systemctl >/dev/null 2>&1; then
    echo "[+] Système avec systemd détecté"

    SERVICE_PATH="/etc/systemd/system/${SERVICE_NAME}.service"

    echo "[+] Création du service systemd..."
    cat <<EOF > "$SERVICE_PATH"
[Unit]
Description=Argos Interconnection Agent
After=network.target

[Service]
ExecStart=$PYTHON_PATH $INSTALL_DIR/$SCRIPT_NAME
WorkingDirectory=$INSTALL_DIR
Restart=always
User=root
Group=root
StandardOutput=syslog
StandardError=syslog
SyslogIdentifier=$SERVICE_NAME

[Install]
WantedBy=multi-user.target
EOF

    echo "[+] Activation via systemd..."
    systemctl daemon-reexec
    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    systemctl restart "$SERVICE_NAME"
    systemctl status "$SERVICE_NAME" --no-pager

else
    echo "[+] Ancien système détecté (sans systemd), utilisation de init.d..."

    INIT_SCRIPT="/etc/init.d/$SERVICE_NAME"
    cat <<EOF > "$INIT_SCRIPT"
#!/bin/sh
### BEGIN INIT INFO
# Provides:          $SERVICE_NAME
# Required-Start:    \$remote_fs \$syslog
# Required-Stop:     \$remote_fs \$syslog
# Default-Start:     2 3 4 5
# Default-Stop:      0 1 6
# Short-Description: Argos Agent
### END INIT INFO

case "\$1" in
  start)
    echo "Starting Argos Agent"
    nohup $PYTHON_PATH $INSTALL_DIR/$SCRIPT_NAME >/dev/null 2>&1 &
    ;;
  stop)
    echo "Stopping Argos Agent"
    pkill -f "$INSTALL_DIR/$SCRIPT_NAME"
    ;;
  restart)
    \$0 stop
    sleep 1
    \$0 start
    ;;
  *)
    echo "Usage: /etc/init.d/$SERVICE_NAME {start|stop|restart}"
    exit 1
    ;;
esac

exit 0
EOF

    chmod +x "$INIT_SCRIPT"
    update-rc.d "$SERVICE_NAME" defaults
    service "$SERVICE_NAME" start
fi

echo "[✔] Déploiement terminé."