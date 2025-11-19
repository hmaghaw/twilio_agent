## Install Docker and docker-compose
```angular2html
chmod +x install_docker.sh
. install_docker.sh
```
## Elastic IP
```angular2html
34.199.192.157
```

# Create Nginx Config
```angular2html
sudo dnf install -y nginx

sudo systemctl enable nginx
sudo systemctl start nginx
sudo systemctl status nginx

```

```angular2html
sudo nano /etc/nginx/conf.d/twilio-websocket.polydial.com.conf
sudo nginx -t
sudo systemctl reload nginx

```