# Tradeict API Backend - Nginx + SSL Deployment

Complete guide for exposing the FastAPI backend at https://api.tradeictnetwork.site

---

## 📋 Overview

- **Backend**: FastAPI running on port 8001
- **Domain**: https://api.tradeictnetwork.site
- **Reverse Proxy**: Nginx with SSL (Let's Encrypt)
- **Health Check**: /health endpoint

---

## 🚀 Quick Deployment

```bash
# 1. Install Nginx
sudo apt update
sudo apt install nginx -y

# 2. Copy Nginx configuration
sudo cp /app/backend/nginx-api.conf /etc/nginx/sites-available/api.tradeictnetwork.site
sudo ln -s /etc/nginx/sites-available/api.tradeictnetwork.site /etc/nginx/sites-enabled/

# 3. Test Nginx configuration
sudo nginx -t

# 4. Install Certbot
sudo apt install certbot python3-certbot-nginx -y

# 5. Get SSL certificate
sudo certbot --nginx -d api.tradeictnetwork.site

# 6. Reload Nginx
sudo systemctl reload nginx

# 7. Verify
curl https://api.tradeictnetwork.site/health
```

---

## Step-by-Step Deployment

### Step 1: Verify Backend is Running

```bash
# Check if backend is running on port 8001
curl http://localhost:8001/health

# Expected response:
# {"status":"ok","service":"tradeict-api"}

# If not running, check supervisor
sudo supervisorctl status backend

# If stopped, start it
sudo supervisorctl start backend
```

---

### Step 2: Install Nginx

```bash
# Update system
sudo apt update

# Install Nginx
sudo apt install nginx -y

# Check Nginx status
sudo systemctl status nginx

# Enable Nginx to start on boot
sudo systemctl enable nginx
```

---

### Step 3: Configure Nginx for API

```bash
# Copy the Nginx configuration
sudo cp /app/backend/nginx-api.conf /etc/nginx/sites-available/api.tradeictnetwork.site

# Create symbolic link to enable the site
sudo ln -s /etc/nginx/sites-available/api.tradeictnetwork.site /etc/nginx/sites-enabled/

# Test Nginx configuration
sudo nginx -t

# If test passes, reload Nginx
sudo systemctl reload nginx
```

**Note**: At this point, the API will be accessible via HTTP at `http://api.tradeictnetwork.site`

---

### Step 4: Install Certbot and Obtain SSL Certificate

```bash
# Install Certbot
sudo apt install certbot python3-certbot-nginx -y

# Obtain SSL certificate
sudo certbot --nginx -d api.tradeictnetwork.site

# Follow the prompts:
# 1. Enter email address for urgent renewal notifications
# 2. Agree to Terms of Service
# 3. Decide whether to share email with EFF (optional)
# 4. Choose to redirect HTTP to HTTPS (recommended: Yes)
```

**Certbot will automatically:**
- Issue SSL certificate from Let's Encrypt
- Update Nginx configuration to use SSL
- Set up automatic certificate renewal

---

### Step 5: Verify SSL Certificate

```bash
# Check certificate status
sudo certbot certificates

# Test SSL configuration
curl https://api.tradeictnetwork.site/health

# Expected response:
# {"status":"ok","service":"tradeict-api"}
```

---

### Step 6: Configure Firewall

```bash
# Allow HTTP and HTTPS
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# Check firewall status
sudo ufw status
```

---

## 🔍 Verification

### Test Endpoints

```bash
# 1. Health check
curl https://api.tradeictnetwork.site/health

# 2. Test API endpoint (with auth)
curl -X POST https://api.tradeictnetwork.site/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "testadmin@tradeict.com",
    "password": "TestAdmin123!"
  }'

# Should return token and user data

# 3. Test admin endpoint
curl https://api.tradeictnetwork.site/api/admin/overview \
  -H "Authorization: Bearer YOUR_TOKEN_HERE"
```

### Check SSL Certificate

```bash
# Check certificate expiry
openssl s_client -connect api.tradeictnetwork.site:443 -servername api.tradeictnetwork.site < /dev/null 2>/dev/null | openssl x509 -noout -dates

# Verify SSL grade
# Visit: https://www.ssllabs.com/ssltest/analyze.html?d=api.tradeictnetwork.site
```

---

## 🔄 Management Commands

### Backend Management

```bash
# Check backend status
sudo supervisorctl status backend

# Restart backend
sudo supervisorctl restart backend

# View backend logs
sudo tail -f /var/log/supervisor/backend.out.log
sudo tail -f /var/log/supervisor/backend.err.log
```

### Nginx Management

```bash
# Test configuration
sudo nginx -t

# Reload Nginx (apply config changes without downtime)
sudo systemctl reload nginx

# Restart Nginx
sudo systemctl restart nginx

# Check status
sudo systemctl status nginx

# View access logs
sudo tail -f /var/log/nginx/api.tradeictnetwork.site.access.log

# View error logs
sudo tail -f /var/log/nginx/api.tradeictnetwork.site.error.log
```

### SSL Certificate Management

```bash
# Check certificate status
sudo certbot certificates

# Renew certificate manually
sudo certbot renew

# Test renewal (dry run)
sudo certbot renew --dry-run

# Auto-renewal is configured by default via cron/systemd timer
```

---

## 🔧 Configuration Details

### Backend Configuration

**Port**: 8001  
**Host**: 0.0.0.0 (listens on all interfaces)  
**Health Check**: GET /health

### Nginx Configuration

**Upstream**: 127.0.0.1:8001  
**Server Name**: api.tradeictnetwork.site  
**SSL Protocols**: TLSv1.2, TLSv1.3  
**Max Upload Size**: 10MB (for KYC documents)

### CORS Configuration

The backend is configured to allow requests from:
- http://localhost:3000 (mobile dev)
- http://localhost:3001 (admin dev)
- https://cloudtunnel-app.preview.emergentagent.com (preview)
- https://cloudtunnel-app.preview.emergentagent.com (preview)
- https://admin.tradeictnetwork.site (admin production)
- https://api.tradeictnetwork.site (self)

---

## 🐛 Troubleshooting

### Backend Not Accessible

**Issue**: Cannot reach backend at localhost:8001

```bash
# Check if backend is running
sudo supervisorctl status backend

# If stopped, check logs
sudo tail -100 /var/log/supervisor/backend.err.log

# Restart backend
sudo supervisorctl restart backend

# Check port
sudo lsof -i :8001
```

### Nginx Configuration Error

**Issue**: `nginx -t` fails

```bash
# Check syntax errors
sudo nginx -t

# Common issues:
# 1. Duplicate server_name
# 2. Missing semicolons
# 3. Invalid directives

# Fix and test again
sudo nano /etc/nginx/sites-available/api.tradeictnetwork.site
sudo nginx -t
```

### SSL Certificate Issues

**Issue**: Certificate not obtained or expired

```bash
# Check certificate status
sudo certbot certificates

# Renew certificate
sudo certbot renew --force-renewal

# Check DNS
nslookup api.tradeictnetwork.site

# Ensure port 80 is accessible (required for ACME challenge)
sudo ufw allow 80/tcp
```

### CORS Errors

**Issue**: "CORS policy" error in browser

```bash
# Verify CORS configuration in backend
cat /app/backend/server.py | grep -A10 "CORSMiddleware"

# Restart backend after CORS changes
sudo supervisorctl restart backend

# Check if origin is allowed
curl -H "Origin: https://admin.tradeictnetwork.site" \
     -H "Access-Control-Request-Method: POST" \
     -X OPTIONS \
     https://api.tradeictnetwork.site/api/auth/login -v
```

### Health Check Failing

**Issue**: /health returns error or timeout

```bash
# Test directly on backend
curl http://localhost:8001/health

# Test through Nginx
curl http://localhost:80/health

# Test with SSL
curl https://api.tradeictnetwork.site/health

# Check Nginx error log
sudo tail -50 /var/log/nginx/api.tradeictnetwork.site.error.log
```

---

## 📊 Monitoring

### Real-time Logs

```bash
# Backend logs
sudo tail -f /var/log/supervisor/backend.out.log

# Nginx access logs
sudo tail -f /var/log/nginx/api.tradeictnetwork.site.access.log

# Nginx error logs
sudo tail -f /var/log/nginx/api.tradeictnetwork.site.error.log

# Combined monitoring (requires multitail)
sudo apt install multitail -y
sudo multitail \
  /var/log/supervisor/backend.out.log \
  /var/log/nginx/api.tradeictnetwork.site.access.log
```

### Performance Monitoring

```bash
# Check Nginx connections
sudo netstat -an | grep :443 | wc -l

# Check backend process
ps aux | grep uvicorn

# Check resource usage
htop

# Check disk space
df -h
```

---

## 🔐 Security Checklist

- [x] SSL certificate installed and configured
- [x] HTTPS enforced (HTTP redirects to HTTPS)
- [x] Security headers configured (HSTS, X-Frame-Options, etc.)
- [x] CORS properly configured
- [x] Firewall allows only necessary ports (80, 443)
- [x] Backend not directly exposed to internet
- [x] Nginx acts as reverse proxy
- [x] Health check endpoint available
- [x] Logs properly configured

---

## 🔄 Auto-Renewal

SSL certificates from Let's Encrypt expire every 90 days. Certbot automatically sets up renewal.

### Check Auto-Renewal

```bash
# Check systemd timer
sudo systemctl list-timers | grep certbot

# Or check cron job
sudo crontab -l | grep certbot

# Test renewal (dry run)
sudo certbot renew --dry-run
```

---

## 📈 Load Balancing (Optional)

If you need to scale:

```bash
# Multiple backend instances
upstream api_backend {
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
    server 127.0.0.1:8003;
    keepalive 64;
}
```

---

## 🎯 Quick Reference

| Command | Purpose |
|---------|---------|
| `sudo systemctl reload nginx` | Reload Nginx config |
| `sudo supervisorctl restart backend` | Restart backend |
| `sudo certbot renew` | Renew SSL certificate |
| `sudo nginx -t` | Test Nginx config |
| `curl https://api.tradeictnetwork.site/health` | Test health |

---

## 📋 Deployment Checklist

- [ ] Backend running on port 8001
- [ ] Nginx installed and configured
- [ ] Domain `api.tradeictnetwork.site` points to server IP
- [ ] Nginx configuration copied and enabled
- [ ] Nginx test passes (`nginx -t`)
- [ ] Certbot installed
- [ ] SSL certificate obtained
- [ ] Firewall configured (ports 80, 443 open)
- [ ] HTTP redirects to HTTPS
- [ ] Health check returns 200: `/health`
- [ ] API endpoints accessible via HTTPS
- [ ] CORS working (no errors from admin web)
- [ ] Logs are clean (no errors)

---

## 🔑 Test Credentials

```
Email: testadmin@tradeict.com
Password: TestAdmin123!
```

---

## 📄 Configuration Files

- **Nginx Config**: `/app/backend/nginx-api.conf`
- **Backend**: `/app/backend/server.py`
- **Supervisor**: `/etc/supervisor/conf.d/supervisord.conf`

---

**Deployment Complete!** 🎉

Access your API at: https://api.tradeictnetwork.site
