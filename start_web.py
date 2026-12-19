"""Run password-protected single-owner studio behind a TLS-terminating host."""
import os, subprocess, sys, signal, time, secrets
from pathlib import Path

def main():
    os.umask(0o077)
    env=os.environ.copy()
    password=env.pop('DEXY_STUDIO_PASSWORD','')
    if len(password)<16 or len(password.encode())>72:
        raise SystemExit('Set DEXY_STUDIO_PASSWORD to a strong private password (16–72 UTF-8 bytes).')
    # Caddy reads the password on stdin; only bcrypt hash is exposed to its config.
    hashed=subprocess.run(['caddy','hash-password','--bcrypt-cost','12'],input=password+'\n',text=True,capture_output=True,check=True).stdout.strip()
    if not hashed.startswith(('$2a$','$2b$','$2y$')): raise SystemExit('Could not generate password hash.')
    del password
    os.environ.pop('DEXY_STUDIO_PASSWORD',None)
    env['DEXY_PASSWORD_HASH']=hashed
    data=Path(env.get('DEXY_DATA_DIR','/var/data/projects'))
    data.mkdir(parents=True,exist_ok=True)
    env['STREAMLIT_SERVER_COOKIE_SECRET']=secrets.token_urlsafe(48)
    # Keep provider keys out of reverse proxy environment.
    proxy_env={k:v for k,v in env.items() if k not in ('ARGOLINK_API_KEY','OPENAI_API_KEY','STREAMLIT_SERVER_COOKIE_SECRET') and not k.startswith(('DEXY_FB_','DEXY_YT_'))}
    stream_env={k:v for k,v in env.items() if k!='DEXY_PASSWORD_HASH'}
    children=[]
    def stop(*_):
        for p in children:
            if p.poll() is None:p.terminate()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:
        children.append(subprocess.Popen([sys.executable,'-m','streamlit','run','app.py','--server.baseUrlPath=tools'],env=stream_env))
        children.append(subprocess.Popen([sys.executable,'studio_web.py'],env=stream_env))
        children.append(subprocess.Popen(['caddy','run','--config','Caddyfile','--adapter','caddyfile'],env=proxy_env))
        names=['Advanced Streamlit tools','Native Dexy 4.0 web server','Caddy authentication proxy']
        reported=set()
        while True:
            for i,child in enumerate(children):
                rc=child.poll()
                if rc is not None and i not in reported:
                    print(f'{names[i]} exited with code {rc}.',file=sys.stderr,flush=True)
                    reported.add(i)
            # Keep the new primary interface running if optional legacy tools exit.
            if children[1].poll() is not None or children[2].poll() is not None:break
            time.sleep(.5)
    finally:
        stop()
        for p in children:
            try:p.wait(timeout=8)
            except subprocess.TimeoutExpired:p.kill();p.wait()
    return 1 if any(p.returncode not in (0,-15) for p in children) else 0
if __name__=='__main__':raise SystemExit(main())
