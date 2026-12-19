"""Desktop QR login for GitHub Actions. No file writes or external web server."""
import asyncio
import base64
import queue
import threading
import tkinter as tk
from tkinter import ttk
import webbrowser
import httpx
from miqr import Scan, LoginError, payload
from mi_login import ACCOUNT, SID


async def confirm(uid,token):
    async with httpx.AsyncClient(timeout=20,follow_redirects=False) as c:
        r = await c.get(ACCOUNT+"serviceLogin",params={"sid":SID,"_json":"true"},
                        headers={"Cookie":f"userId={uid}; passToken={token}"})
        d = payload(r)
        if str(d.get("userId"))!=uid:
            raise LoginError("账号验证失败，请重新扫码")
        return d.get("passToken") or token


def main():
    root=tk.Tk()
    root.title("MiSync · 小米账号授权")
    box=ttk.Frame(root,padding=20)
    box.pack()
    status=ttk.Label(box,text="正在向小米申请二维码…",wraplength=440)
    status.pack(pady=8)
    image=ttk.Label(box)
    image.pack()
    closed=threading.Event()
    scan=Scan("desktop")
    result=queue.Queue()

    async def authorize():
        async with httpx.AsyncClient(timeout=15,follow_redirects=False) as client:
            return await scan.authorize(client,lambda:not closed.is_set(),confirm)

    def worker():
        try:
            result.put(asyncio.run(authorize()))
        except LoginError as exc:
            result.put(str(exc))
        except Exception:
            result.put("登录失败，请检查网络并重新打开程序。")

    def poll():
        if not result.empty():
            value=result.get()
            image.destroy()
            if isinstance(value,str):
                status.config(text=value)
                return
            uid,token=value
            status.config(text="请核对账号尾号 "+uid[-4:]+"。只将令牌粘贴到自己仓库的 Secrets。")
            def copy(name,value):
                root.clipboard_clear()
                root.clipboard_append(value)
                status.config(text=name+" 已复制。保存后请清理剪贴板和剪贴板历史。")
            ttk.Button(box,text="复制 MI_PASS_TOKEN",command=lambda:copy("MI_PASS_TOKEN",token)).pack(pady=6)
            ttk.Button(box,text="复制 MI_USER_ID",command=lambda:copy("MI_USER_ID",uid)).pack(pady=6)
            ttk.Button(box,text="打开 GitHub 仓库列表",command=lambda:webbrowser.open("https://github.com/dashboard")).pack(pady=6)
            ttk.Button(box,text="清空当前剪贴板",command=root.clipboard_clear).pack(pady=6)
            return
        status.config(text=scan.message)
        data=scan.image
        if data and not hasattr(image,"qr"):
            image.qr=tk.PhotoImage(data=base64.b64encode(data).decode())
            image.config(image=image.qr)
        if not data:
            image.config(image="")
        root.after(200,poll)

    threading.Thread(target=worker,daemon=True).start()
    root.after(200,poll)
    root.mainloop()
    closed.set()


if __name__=="__main__":
    main()
