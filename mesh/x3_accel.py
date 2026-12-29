"""Socket-activated, single-use X3 adapter, separate from the network worker."""
import ast
import io
import json
import os
from pathlib import Path
import socket
import struct

def ros():
    import rclpy
    from std_msgs.msg import String
    rclpy.init(args=[])
    node=rclpy.create_node('qilo_health')
    try:
        pub=node.create_publisher(String,'/qilo/health',1)
        seen=[]
        sub=node.create_subscription(String,'/qilo/health',lambda m:seen.append(m.data),1)
        pub.publish(String(data='qilo-ready'))
        for _ in range(8):
            rclpy.spin_once(node,timeout_sec=.08)
            if seen:break
        if seen!=['qilo-ready']:raise ValueError()
        return 'ROS 2 Humble · 隔离域 191 · /qilo/health 发布与订阅验证成功'
    finally:
        node.destroy_node()
        rclpy.shutdown()

def classify(data):
    from PIL import Image
    import numpy as np
    base=Path('/app/pydev_demo')
    with Image.open(io.BytesIO(data),formats=['JPEG','PNG']) as im:
        if im.width*im.height>4000000:raise ValueError()
        rgb=np.asarray(im.convert('RGB').resize((224,224)),dtype=np.int32)
    r,g,b=rgb.transpose(2,0,1)
    y=((66*r+129*g+25*b+128)>>8)+16
    u=((-38*r-74*g+112*b+128)>>8)+128
    v=((112*r-94*g-18*b+128)>>8)+128
    uv=np.stack([u[::2,::2],v[::2,::2]],axis=-1)
    nv12=np.concatenate((y.ravel(),uv.ravel())).astype('uint8')
    users=Path('/sys/devices/system/bpu/users').read_text()
    if any(line.strip() and not line.startswith(('*','user')) for line in users.splitlines()):raise ValueError()
    if int(Path('/sys/devices/system/bpu/ratio').read_text())>0:raise ValueError()
    from hobot_dnn import pyeasy_dnn
    model=pyeasy_dnn.load(str(base/'models/mobilenetv1_224x224_nv12.bin'))[0]
    logits=model.forward(nv12)[0].buffer.flatten()
    labels=ast.literal_eval((base/'01_basic_sample/imagenet1000_clsidx_to_labels.txt').read_text())
    if len(logits)!=1000:raise ValueError()
    return 'X3 BPU · MobileNet V1 · 前三类 '+ ' / '.join(labels[int(i)].split(',')[0] for i in logits.argsort()[-3:][::-1])

def main():
    with socket.socket(fileno=0) as sock:
        _,uid,_=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid!=Path('/run/jarvis-edge').stat().st_uid:return
        sock.settimeout(3)
        try:
            raw=sock.makefile('rb').read(2097153)
            if not 0<len(raw)<=2097152:raise ValueError()
            result=ros() if raw==b'ros' else classify(raw)
            msg=dict(ok=True,text=result)
        except Exception as exc:
            print(type(exc).__name__,flush=True)
            msg=dict(ok=False)
        sock.sendall(json.dumps(msg).encode()+b'\n')

if __name__=='__main__':main()
