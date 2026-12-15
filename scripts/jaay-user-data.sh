#!/bin/bash
set -euo pipefail
exec >>/var/log/jaay-userdata.log 2>&1

printf 'Jaay P2 user data: debut\n'

dnf install -y httpd

install -d -m 0755 /var/www/html

base64 -d > /tmp/jaay-web.tar.gz <<'PAYLOAD'
__JAAY_WEB_TAR_GZ_BASE64__
PAYLOAD

tar -xzf /tmp/jaay-web.tar.gz -C /var/www/html
rm -f /tmp/jaay-web.tar.gz

chmod 0644 /var/www/html/index.html /var/www/html/style.css \
           /var/www/html/app.js /var/www/html/catalogue.json

test -s /var/www/html/index.html
test -s /var/www/html/style.css
test -s /var/www/html/app.js
test -s /var/www/html/catalogue.json

cat > /etc/httpd/conf.d/jaay.conf <<'EOF'
<Directory "/var/www/html">
    Options -Indexes
    AllowOverride None
    Require all granted
</Directory>
AddType application/json .json
AddType text/javascript .js
EOF

httpd -t
systemctl enable --now httpd
systemctl is-active httpd

curl --fail --silent --show-error http://127.0.0.1/catalogue.json > /dev/null

printf 'Jaay P2 user data: termine\n'
