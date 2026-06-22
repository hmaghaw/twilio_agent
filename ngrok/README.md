in Bash Terminal
```angular2html
export $(grep NGROK_AUTHTOKEN .env | xargs)  
ngrok http 8000
```