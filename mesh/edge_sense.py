"""Opt-in producer. Only run against a dedicated camera or exported image / sensor JSON."""
import argparse
import json
import os
import time
from pathlib import Path

class Vision:
    def __init__(self):
        import cv2
        self.cv=cv2
        cv2.setNumThreads(1)
        self.hog=cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        self.previous=None

    def read(self,frame):
        cv=self.cv
        if frame is None:raise ValueError('missing frame')
        image=cv.resize(frame,(400,300))
        gray=cv.GaussianBlur(cv.cvtColor(image,cv.COLOR_BGR2GRAY),(11,11),0)
        boxes,_=self.hog.detectMultiScale(image,winStride=(8,8),scale=1.08)
        result={'person':bool(len(boxes))}
        if self.previous is not None:
            delta=cv.absdiff(gray,self.previous)
            result['motion']=bool((delta>26).mean()>.05)
        self.previous=gray
        return result

def publish(output,values):
    if not values:return
    tmp=output.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(stamp=int(time.monotonic()),values=values),allow_nan=False))
    tmp.replace(output)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--image',type=Path)
    p.add_argument('--camera',type=int)
    p.add_argument('--sensor',type=Path)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--once',action='store_true')
    args=p.parse_args()
    if not (args.image or args.camera is not None or args.sensor):p.error('Select a source')
    vision=Vision() if args.image or args.camera is not None else None
    while True:
        values={}
        if args.sensor:
            try:
                if args.sensor.stat().st_size<=2048 and abs(time.time()-args.sensor.stat().st_mtime)<20:
                    raw=json.loads(args.sensor.read_text())
                    if isinstance(raw,dict):values={k:raw[k] for k in ('temperature','humidity','button','motion') if k in raw}
            except (ValueError,OSError):pass
        if vision:
            try:
                if args.camera is not None:
                    camera=vision.cv.VideoCapture(args.camera)
                    try:frame=camera.read()[1]
                    finally:camera.release()
                elif abs(time.time()-args.image.stat().st_mtime)<20:frame=vision.cv.imread(str(args.image))
                else:frame=None
                values.update(vision.read(frame))
            except (OSError,ValueError,vision.cv.error):pass
        publish(args.output,values)
        if args.once:return
        time.sleep(5)

if __name__=='__main__':main()
