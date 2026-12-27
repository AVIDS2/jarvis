"""Small online trend model. Predict near-term pressure without collecting personal sensors."""
from collections import deque

class Forecast:
    def __init__(self):
        self.window=deque(maxlen=12)

    def observe(self,now,sample):
        if self.window and now-self.window[-1][0]>45:
            self.window.clear()
        self.window.append((now,dict(sample)))
        def estimate(name,limit):
            rows=[(t-now,s.get(name)) for t,s in self.window if s.get(name) is not None]
            if len(rows)<4 or rows[-1][0]!=0 or rows[0][0]>-25: return None
            avg=sum(t for t,_ in rows)/len(rows)
            norm=sum((t-avg)**2 for t,_ in rows)
            slope=sum((t-avg)*v for t,v in rows)/norm
            return round(rows[-1][1]+max(-limit,min(limit,30*slope)),1)
        temp,ram=estimate('soc_c',10),estimate('free_mb',384)
        if temp is not None and temp>=75 or ram is not None and ram<300:
            status='pressure'
        elif temp is None or ram is None: status='unknown'
        else: status='normal'
        return dict(trend=status,soc_30s=temp,free_30s=ram)
