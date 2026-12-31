# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Compare two lines of sight against static world geometry. See docs/SIGHTLINES.md."""

import argparse
import json
import math
import subprocess
from pathlib import Path
import numpy as np
import xray_level as level

# Unreal coordinates are left-handed. Only mirror Y when drawing.
FLIP = np.array([1.0, -1.0, 1.0])
NOT_SOLID, PORTAL = 0x8, 0x04000000


def surfaces(pkg):
    models = [e for e in pkg.exports if pkg.class_of(e) == 'Model' and e['size'] > 0]
    if not models:
        raise ValueError('No level model')
    model = level.read_model(pkg, max(models, key=lambda e: e['size']), light=False)
    for first, surf, count, _ in model['nodes']:
        if count < 3:
            continue
        _, flags, _, normal, *_ = model['surfs'][surf]
        if flags & (NOT_SOLID | PORTAL | level.BACKDROP):
            continue
        yield model['pts'][model['verts'][first : first + count]], model['vec'][normal]


def load(path):
    tri, nor = [], []
    for pts, n in surfaces(level.Package(path)):
        for i in range(1, len(pts) - 1):
            tri.append([pts[0], pts[i], pts[i + 1]])
            nor.append(n)
    if not tri:
        raise ValueError('No solid world polygons')
    return np.array(tri, float), np.array(nor, float)


def validate(cfg):
    def number(x, low=-1e7, high=1e7):
        if type(x) not in (int, float) or not low <= x <= high:
            raise ValueError(f'Expected a number in [{low}, {high}], got {x!r}')

    def triple(v, low=-1e7, high=1e7):
        if not isinstance(v, list) or len(v) != 3:
            raise ValueError('Expected three components')
        for x in v:
            number(x, low, high)

    number(cfg['seconds'], 0.01, 3600)
    number(cfg['fps'], 1, 240)
    if round(cfg['seconds'] * cfg['fps']) < 1:
        raise ValueError('Duration below one frame')
    if len(cfg['size']) != 2 or any(type(x) != int or x % 2 or not 32 <= x <= 8192 for x in cfg['size']):
        raise ValueError('Use even dimensions between 32 and 8192')
    triple(cfg['target'])
    number(cfg['sky_z'])
    number(cfg['clip_z'])
    keys = cfg['camera']
    if len(keys) < 2 or keys[0]['t'] != 0 or keys[-1]['t'] < cfg['seconds']:
        raise ValueError('Camera must span the shot from t=0')
    prev = -1
    for key in keys:
        number(key['t'], 0)
        if key['t'] <= prev:
            raise ValueError('Camera times must increase')
        prev = key['t']
        number(key['fov'], 1, 175)
        triple(key['eye'])
        triple(key['look'])
        if key['eye'] == key['look']:
            raise ValueError('Camera needs a direction')
    if len(cfg['rays']) != 2:
        raise ValueError('Supply two rays')
    for ray in cfg['rays']:
        triple(ray['from'])
        triple(ray['color'], 0, 1)
        if ray['from'] == cfg['target']:
            raise ValueError('Empty ray')
        if not isinstance(ray['name'], str):
            raise ValueError('Give each ray a name')
        for k in ('on', 'fire', 'dim', 'ghost'):
            number(ray[k], 0)
        number(ray['dim_to'], 0, 1)
        number(ray['travel'], 1e-5)
        if ray['fire'] < ray['on']:
            raise ValueError('Marker must appear before firing')


def trace(tri, s, e):
    """First solid polygon between s and e, or None when the line is clear."""
    a, b, c = tri.transpose(1, 0, 2)
    e1, e2 = b - a, c - a
    s = np.asarray(s, float)
    d = np.asarray(e, float) - s
    p = np.cross(d, e2)
    det = (e1 * p).sum(1)
    t = s - a
    q = np.cross(t, e1)
    with np.errstate(divide='ignore', invalid='ignore'):
        u = (t * p).sum(1) / det
        v = (q * d).sum(1) / det
        k = (e2 * q).sum(1) / det
        ok = (abs(det) > 1e-8) & (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1.0000001) & (k > 1e-5) & (k < 0.99999)
    return s + d * k[ok].min() if ok.any() else None


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def spline(keys, t):
    """C1 Hermite through uneven keys (monotone-limited tangents, so no overshoot)."""
    T = np.array([k['t'] for k in keys], float)
    P = np.array([k['eye'] + k['look'] + [k['fov']] for k in keys], float)
    S = np.diff(P, axis=0) / np.diff(T)[:, None]
    M = np.zeros_like(P)
    M[0] = S[0] * 0.6
    h = np.diff(T)[:, None]
    a, b = S[:-1], S[1:]
    with np.errstate(divide='ignore', invalid='ignore'):
        w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
        M[1:-1] = np.where(a * b > 0, (w1 + w2) / (w1 / a + w2 / b), 0)
    M[-1] = S[-1] * 0.35
    i = int(np.clip(np.searchsorted(T, t) - 1, 0, len(T) - 2))
    H = T[i + 1] - T[i]
    u = (t - T[i]) / H
    r = (
        (2 * u**3 - 3 * u * u + 1) * P[i]
        + (u**3 - 2 * u * u + u) * H * M[i]
        + (3 * u * u - 2 * u**3) * P[i + 1]
        + (u**3 - u * u) * H * M[i + 1]
    )
    return r[:3] * FLIP, r[3:6] * FLIP, r[6]


def view(eye, look, up=(0, 0, 1)):
    f = look - eye
    if np.linalg.norm(f) < 1e-7:
        raise ValueError('Camera passes through its subject')
    f /= np.linalg.norm(f)
    r = np.cross(f, (0, 1, 0) if abs(f[2]) > 0.999999 else up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = r, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m, r, u, f


VS = """#version 330
in vec3 p; in vec3 n; uniform mat4 M; out vec3 P; flat out vec3 N;
void main(){ P=p; N=n; gl_Position=M*vec4(p,1); }"""
GF = """#version 330
in vec3 P; flat in vec3 N; uniform vec3 eye; uniform float clipz; layout(location=0) out vec4 oP; layout(location=1) out vec4 oN;
void main(){ if(P.z>clipz || dot(N,eye-P)<0.) discard; oP=vec4(P,1); oN=vec4(N,1); }"""
SF = """#version 330
in vec3 P; flat in vec3 N; uniform vec3 L; uniform float clipz;
void main(){ if(P.z>clipz || dot(N,L)<0.) discard; }"""
QV = """#version 330
in vec2 q; out vec2 uv; void main(){ uv=q*.5+.5; gl_Position=vec4(q,0,1); }"""
SHADE = """#version 330
in vec2 uv; out vec4 o; uniform sampler2D gP,gN; uniform sampler2DShadow sh; uniform mat4 VP,LM; uniform vec3 eye,L,R,U,F,tgt;
uniform vec2 px; uniform float tanv,asp,clipz,frame,time,reveal,baseZ;
uniform vec3 A[2],B[2],E[2],col[2]; uniform float prog[2],lit[2],ghost[2],since[2],blocked[2],mark[2];
float h(vec2 p){ return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715)))); }
float line(float d,float w){ return exp(-d*d/(w*w)); }
void main(){
 vec2 c=uv*2.-1.; vec3 rd=normalize(F+R*c.x*tanv*asp+U*c.y*tanv);
 vec4 g=texture(gP,uv); vec3 bg=mix(vec3(.004,.008,.016),vec3(.012,.026,.045),exp(-dot(c*vec2(.8,1.1),c)*1.2)); vec3 C=bg; float dist=1e9;
 if(g.a>.5){
  vec3 P=g.xyz,N=normalize(texture(gN,uv).xyz); dist=length(P-eye);
  // ambient occlusion at two scales
  float a=6.2831*h(gl_FragCoord.xy+frame*5.588), occ=0.; vec3 t=normalize(abs(N.z)<.9?cross(N,vec3(0,0,1)):cross(N,vec3(1,0,0))),b=cross(N,t);
  for(int i=0;i<18;i++){ float k=(float(i)+.5)/18.,r=sqrt(k),f=a+float(i)*2.39996; float rad=(i%2==0?70.:330.);
   vec3 s=P+N*2.+(t*cos(f)*r+b*sin(f)*r+N*sqrt(1.-k))*rad*(.25+.75*fract(k*7.3+a));
   vec4 q=VP*vec4(s,1); vec2 suv=q.xy/q.w*.5+.5; vec4 o2=texture(gP,suv);
   if(o2.a>.5){ float dz=dot(s-eye,F)-dot(o2.xyz-eye,F); if(dz>2.) occ+=1.-smoothstep(rad*.6,rad*2.5,dz); } }
  float ao=pow(1.-occ/18.,1.7);
  vec4 q=LM*vec4(P+N*5.,1); vec3 sc=q.xyz/q.w*.5+.5; float s=0.;
  for(int i=0;i<12;i++){ float f=a+float(i)*2.39996; s+=texture(sh,vec3(sc.xy+vec2(cos(f),sin(f))*sqrt((float(i)+.5)/12.)*.0016,sc.z-.0006)); } s/=12.;
  float hgt=clamp((P.z-baseZ+340.)/1400.,0.,1.);
  vec3 stone=mix(vec3(.13,.22,.29),vec3(.52,.47,.40),smoothstep(.05,.85,hgt)); if(N.z>.6) stone*=1.35;
  float nl=max(dot(N,L),0.);
  C=stone*(nl*s*vec3(.92,.72,.50)+ao*(vec3(.09,.16,.26)*(.55+.45*N.z)+vec3(.05,.07,.1)));
  // drawn edges: creases and silhouettes from the real surfaces
  float e=0.; for(int i=0;i<4;i++){ vec2 d=vec2(i==0?1:i==1?-1:0,i==2?1:i==3?-1:0)*px*1.4; vec4 p2=texture(gP,uv+d); vec3 n2=texture(gN,uv+d).xyz;
   e=max(e,p2.a<.5?1.:max(smoothstep(.12,.5,1.-dot(N,n2)),smoothstep(.004,.012,abs(dot(N,p2.xyz-P))/dist))); }
  float fade=exp(-dist*.00018); C+=e*vec3(.14,.34,.46)*fade*(.35+.65*ao);
  // survey contours every 64 units, on walls only
  float z=P.z/64.,fw=fwidth(z); float ct=(1.-smoothstep(0.,1.6,abs(fract(z+.5)-.5)/max(fw,1e-4)))*(1.-smoothstep(.2,.75,abs(N.z)))*(1.-smoothstep(.1,.35,fw)); C+=ct*vec3(.03,.085,.12)*fade;
  C+=line(P.z-clipz,7.)*vec3(.1,.35,.5)*.6;
  C*=smoothstep(-940.,-160.,P.z-baseZ)*.96+.04;
  // light thrown by the lines onto the stone, and the line's plumb trace over the terrain
  for(int i=0;i<2;i++){ vec3 ab=E[i]-A[i]; float k=clamp(dot(P-A[i],ab)/dot(ab,ab),0.,prog[i]); vec3 cl=A[i]+ab*k,v=cl-P; float d2=dot(v,v);
   C+=stone*col[i]*lit[i]*step(.001,prog[i])*1.5*max(dot(N,normalize(v)),.0)*1500./(d2+1500.);
   float len=max(length(ab.xy),1e-5); vec2 f=ab.xy/len; vec2 w=P.xy-A[i].xy; float al=dot(w,f)/len,off=abs(w.x*f.y-w.y*f.x);
   if(al>0.&&al<prog[i]&&P.z<A[i].z+ab.z*al&&(blocked[i]<.5||P.z>A[i].z-90.)) C+=col[i]*lit[i]*line(off,2.2+dist*.0009)*.55*ao;
   float dh=distance(P,E[i]); // impact on stone
   if(blocked[i]>.5&&since[i]>0.){ float w2=since[i]; C+=col[i]*lit[i]*(1.6*exp(-dh/34.)+2.5*exp(-w2*1.1)*line(dh-w2*150.,9.)+.5*line(dh-26.-5.*sin(time*5.),2.)); }
   float da=distance(P.xy,A[i].xy); if(N.z>.5&&abs(P.z-A[i].z+64.)<30.) C+=col[i]*mark[i]*(1.2*line(da-34.,2.5)+.5*exp(-da/30.)); }
  // target rings on the bridge deck
  float dt=distance(P.xy,tgt.xy); if(N.z>.4&&abs(P.z-tgt.z+40.)<60.){ vec3 tc=vec3(1.,.72,.35);
   for(int i=0;i<2;i++) if(blocked[i]<.5&&since[i]>0.){
    tc=mix(tc,col[i]*1.5,clamp(since[i]*2.,0.,1.));
    for(int j=0;j<2;j++){ float r=since[i]-.55*float(j); if(r>0.) C+=tc*2.*exp(-r*1.3)*line(dt-r*300.,14.); } }
   float w=1.5+dist*.0012; C+=tc*reveal*(line(dt-46.,w)+.8*line(dt-92.,w)+.35*exp(-dt/60.)); }
  C=mix(C,bg,1.-exp(-pow(dist/7500.,2.)));
 }
 // the lines themselves: analytic glow, solid where proven, dashed where stone stops them
 for(int i=0;i<2;i++) for(int j=0;j<2;j++){ if(j==1&&blocked[i]<.5) continue;
  vec3 a=j==0?A[i]:E[i],bb=j==0?E[i]:B[i]; float pr=j==0?prog[i]:ghost[i]; if(pr<=0.) continue;
  vec3 ab=(bb-a)*pr,w=eye-a; float A1=dot(ab,ab),b1=dot(rd,ab),d1=dot(rd,w),e1=dot(ab,w);
  float k=clamp((e1-b1*d1)/max(A1-b1*b1,1e-6),0.,1.); vec3 q=a+ab*k; float s=max(dot(q-eye,rd),1.); float d=length(eye+rd*s-q);
  float vis=mix(1.,.07,smoothstep(-4.,12.,s-dist)); float pxw=s*tanv/540.;
  if(j==0){ float r=max(1.5,1.25*pxw); vec3 cc=col[i]; C+=lit[i]*vis*(mix(cc,vec3(1),.45)*3.5*line(d,r)+cc*1.5*line(d,r*3.2)+cc*.16*r*6./(d+r*6.));
   if(since[i]<=0.||blocked[i]<.5){ float head=length(a+ab*k-(a+ab)); C+=cc*lit[i]*vis*3.*exp(-head/60.)*line(d,r*4.)*(since[i]>0.?.3:1.); }
   float pulse=fract(k*length(ab)/420.-time*1.5); if(blocked[i]<.5&&since[i]>0.) C+=cc*vis*2.*line(d,r*2.4)*smoothstep(.86,1.,pulse); }
  else { float r=max(1.,.95*pxw),u=fract(k*length(ab)/52.); C+=col[i]*lit[i]*max(vis,.55)*2.2*line(d,r)*smoothstep(.0,.08,u)*(1.-smoothstep(.47,.55,u)); } }
 for(int i=0;i<2;i++) for(int j=0;j<2;j++){ if(j==1&&since[i]<=0.) continue; vec3 a=j==0?A[i]:E[i]; float s=dot(a-eye,rd),d=length(eye+rd*s-a); if(s<0.) continue;
  float vis=mix(1.,.25,smoothstep(0.,25.,s-dist)),r=max(6.,3.6*s*tanv/540.); float m=j==0?mark[i]:lit[i]*(blocked[i]>.5?1.1+4.*exp(-since[i]*4.):.8+3.*exp(-since[i]*3.));
  C+=vis*m*(mix(col[i],vec3(1),.45)*2.6*line(d,r)+col[i]*.5*exp(-d/(r*4.))); }
 o=vec4(max(C,0.),1); }"""
BLUR = """#version 330
in vec2 uv; out vec4 o; uniform sampler2D s; uniform vec2 d; uniform float cut;
void main(){ vec3 c=vec3(0); float w=0.; for(int i=-6;i<=6;i++){ float k=exp(-float(i*i)/14.); vec3 x=min(texture(s,uv+d*float(i)).rgb,vec3(8)); if(cut>0.) x*=smoothstep(cut,cut*2.5,max(x.r,max(x.g,x.b))); c+=x*k; w+=k; } o=vec4(c/w,1); }"""
FINAL = """#version 330
in vec2 uv; out vec4 o; uniform sampler2D s,b0,b1,b2; uniform float frame,fade; uniform vec2 px;
float h(vec2 p){ return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453); }
void main(){ vec3 c=vec3(0); for(int y=0;y<2;y++)for(int x=0;x<2;x++){ vec3 k=texture(s,uv+(vec2(x,y)-.5)*px).rgb; c+=k/(1.+max(k.r,max(k.g,k.b))); }
 c/=4.; c=c/max(1.-max(c.r,max(c.g,c.b)),.03);
 c+=texture(b0,uv).rgb*.30+texture(b1,uv).rgb*.28+texture(b2,uv).rgb*.25;
 c*=1.18; c=(c*(2.51*c+.03))/(c*(2.43*c+.59)+.14); vec2 v=uv-.5; c*=1.-dot(v,v)*.75;
 c=pow(clamp(c,0.,1.),vec3(1./2.2))*fade; c+=(h(uv*917.+fract(frame*.137))-.5)*.014; o=vec4(c,1); }"""


class Relief:
    def __init__(s, cfg, tri, nor, rays, ss=1):
        import moderngl

        s.cfg, (s.w, s.h) = cfg, cfg['size']
        W, H = s.w * ss, s.h * ss
        s.big = (W, H)
        s.rays = rays
        s.sample = [1 / s.w, 1 / s.h] if ss == 2 else [0.0, 0.0]
        keep = tri[:, :, 2].min(1) < cfg['sky_z']
        tri, nor = tri[keep], nor[keep]
        if not len(tri):
            raise ValueError('sky_z removes all geometry')
        data = np.concatenate([tri * FLIP, np.repeat((nor * FLIP)[:, None], 3, 1)], 2).astype('f4')
        g = s.g = moderngl.create_standalone_context()
        vb = g.buffer(data.tobytes())
        P = lambda v, f: g.program(vertex_shader=v, fragment_shader=f)
        s.pg, s.ps, s.pc, s.pb, s.pf = P(VS, GF), P(VS, SF), P(QV, SHADE), P(QV, BLUR), P(QV, FINAL)
        s.vg = g.vertex_array(s.pg, [(vb, '3f 3f', 'p', 'n')])
        s.vs = g.vertex_array(s.ps, [(vb, '3f 12x', 'p')] if 'n' not in s.ps else [(vb, '3f 3f', 'p', 'n')])
        q = g.buffer(np.array([-1, -1, 3, -1, -1, 3], 'f4').tobytes())
        s.q = {p: g.vertex_array(p, [(q, '2f', 'q')]) for p in (s.pc, s.pb, s.pf)}
        s.tp, s.tn = g.texture((W, H), 4, dtype='f4'), g.texture((W, H), 4, dtype='f2')
        for t in (s.tp, s.tn):
            t.filter = (moderngl.NEAREST,) * 2
            t.repeat_x = t.repeat_y = False
        s.fg = g.framebuffer([s.tp, s.tn], g.depth_renderbuffer((W, H)))

        def tex(w, h, d='f2'):
            t = g.texture((w, h), 4, dtype=d)
            t.repeat_x = t.repeat_y = False
            return t, g.framebuffer([t])

        s.hdr = tex(W, H)
        s.bl = [(tex(s.w // k, s.h // k), tex(s.w // k, s.h // k)) for k in (2, 6, 20)]
        s.out = g.framebuffer([g.renderbuffer((s.w, s.h), 3)])
        st = g.depth_texture((4096, 4096))
        st.compare_func = '<='
        st.repeat_x = st.repeat_y = False
        s.st = st
        L = np.array([0.50, 0.38, 0.78])
        L /= np.linalg.norm(L)
        s.L = L
        points = np.array([cfg['target']] + [r['from'] for r, _ in rays]) * FLIP
        c = points.mean(axis=0)
        radius = max(4096, 2 * np.linalg.norm(points - c, axis=1).max())
        v = view(c + L * (2 * radius), c)[0]
        o = np.diag([1 / radius, 1 / radius, -0.5 / radius, 1.0])
        o[2, 3] = -1
        s.LM = o @ v
        s.set(s.pc, baseZ=cfg['target'][2])
        f = g.framebuffer(depth_attachment=st)
        f.use()
        f.clear(depth=1)
        g.enable(g.DEPTH_TEST)
        s.set(s.ps, M=s.LM, L=L, clipz=cfg['clip_z'])
        s.vs.render()

    def set(s, p, /, **k):
        for n, v in k.items():
            if n not in p:
                continue
            v = np.asarray(v, 'f4')
            if v.ndim == 0:
                p[n].value = (
                    int(v) if n[0] == 'g' and len(n) == 2 or n in ('s', 'sh', 'b0', 'b1', 'b2') else float(v)
                )
            else:
                p[n].write((v.T if v.shape == (4, 4) else v).tobytes())

    def frame(s, t):
        g, cfg = s.g, s.cfg
        eye, look, fov = spline(cfg['camera'], t)
        V, R, U, F = view(eye, look)
        tv = math.tan(math.radians(fov) / 2)
        asp = s.w / s.h
        n, f = 20.0, 30000.0
        Pm = np.array(
            [
                [1 / tv / asp, 0, 0, 0],
                [0, 1 / tv, 0, 0],
                [0, 0, (f + n) / (n - f), 2 * f * n / (n - f)],
                [0, 0, -1, 0],
            ]
        )
        VP = Pm @ V
        s.fg.use()
        s.fg.clear(0, 0, 0, 0, depth=1)
        g.enable(g.DEPTH_TEST)
        s.set(s.pg, M=VP, eye=eye, clipz=cfg['clip_z'])
        s.vg.render()
        g.disable(g.DEPTH_TEST)
        z = {k: [] for k in 'A B E col prog lit ghost since blocked mark'.split()}
        T = np.array(cfg['target'], float) * FLIP
        for r, hit in s.rays:
            z['A'].append(np.array(r['from']) * FLIP)
            z['B'].append(T)
            z['E'].append(T if hit is None else hit * FLIP)
            z['col'].append(r['color'])
            z['prog'].append(smooth((t - r['fire']) / r['travel']))
            z['since'].append(t - r['fire'] - r['travel'])
            z['ghost'].append(smooth((t - r['fire'] - r['travel'] - 0.45) / r['ghost']) if r['ghost'] else 0)
            z['blocked'].append(hit is not None)
            dim = 1 + (r['dim_to'] - 1) * smooth((t - r['dim']) / 0.8)
            z['lit'].append(dim)
            z['mark'].append(dim * smooth((t - r['on']) / 0.5))
        s.tp.use(0)
        s.tn.use(1)
        s.st.use(2)
        fr = round(t * cfg['fps'])
        s.set(
            s.pc,
            gP=0,
            gN=1,
            sh=2,
            VP=VP,
            LM=s.LM,
            eye=eye,
            L=s.L,
            R=R,
            U=U,
            F=F,
            tgt=T,
            px=[1 / s.big[0], 1 / s.big[1]],
            tanv=tv,
            asp=asp,
            clipz=cfg['clip_z'],
            frame=fr % 64,
            time=t,
            reveal=1,
            **z,
        )
        s.hdr[1].use()
        s.q[s.pc].render(vertices=3)
        src = s.hdr[0]
        for i, (a, b) in enumerate(s.bl):
            w, h = a[0].size
            a[1].use()
            src.use(0)
            s.set(s.pb, s=0, d=[1 / w, 0], cut=0.9 if i == 0 else 0)
            s.q[s.pb].render(vertices=3)
            b[1].use()
            a[0].use(0)
            s.set(s.pb, d=[0, 1 / h], cut=0)
            s.q[s.pb].render(vertices=3)
            src = b[0]
        s.out.use()
        s.hdr[0].use(0)
        [b[0].use(i + 1) for i, (a, b) in enumerate(s.bl)]
        s.set(s.pf, s=0, b0=1, b1=2, b2=3, frame=fr, fade=1, px=s.sample)
        s.q[s.pf].render(vertices=3)
        return np.frombuffer(s.out.read(components=3, alignment=1), 'u1').reshape(s.h, s.w, 3)[::-1]


def encode(r, out):
    cfg = r.cfg
    n = round(cfg['fps'] * cfg['seconds'])
    ff = subprocess.Popen(
        [
            'ffmpeg',
            '-n',
            '-loglevel',
            'error',
            '-f',
            'rawvideo',
            '-pix_fmt',
            'rgb24',
            '-s',
            '%dx%d' % (r.w, r.h),
            '-r',
            str(cfg['fps']),
            '-i',
            '-',
            '-an',
            '-vf',
            'scale=out_color_matrix=bt709:out_range=tv',
            '-c:v',
            'libx264',
            '-preset',
            'medium',
            '-crf',
            '15',
            '-threads',
            '4',
            '-pix_fmt',
            'yuv420p',
            '-colorspace',
            'bt709',
            '-color_primaries',
            'bt709',
            '-color_trc',
            'bt709',
            '-movflags',
            '+faststart',
            out,
        ],
        stdin=subprocess.PIPE,
    )
    with ff:
        for i in range(n):
            ff.stdin.write(r.frame(i / cfg['fps']).tobytes())
    if ff.returncode:
        raise RuntimeError(f'FFmpeg exited with {ff.returncode}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path)
    parser.add_argument('output', type=Path, nargs='?', help='New MP4 or PNG, omit for JSON trace report')
    parser.add_argument('--at', nargs='+', type=float, help='Seconds to draw on a PNG contact sheet')
    parser.add_argument('--ss', type=int, choices=(1, 2), default=1, help='Render at 1x or 2x per axis')
    args = parser.parse_args()
    cfg = json.loads(args.scene.read_text(encoding='utf-8-sig'))
    try:
        validate(cfg)
        path = args.scene.parent / cfg['map']
    except (ValueError, TypeError, KeyError) as exc:
        parser.error(f'Invalid scene ({exc})')
    out = args.output
    if args.at and (not out or not all(0 <= t <= cfg['seconds'] for t in args.at)):
        parser.error('Supply a PNG path and preview times inside the shot')
    if out and (out.exists() or out.suffix.lower() != ('.png' if args.at else '.mp4')):
        parser.error('Use a new .png with --at or a new .mp4 for a movie')
    tri, nor = load(path)
    rays = [(ray, trace(tri, ray['from'], cfg['target'])) for ray in cfg['rays']]
    print(
        json.dumps(
            [
                dict(name=ray['name'], clear=hit is None, impact=None if hit is None else hit.tolist())
                for ray, hit in rays
            ]
        ),
        flush=True,
    )
    if not out:
        return
    r = Relief(cfg, tri, nor, rays, args.ss)
    if args.at:
        from PIL import Image

        w = min(960, r.w)
        h = round(w * r.h / r.w)
        sheet = Image.new('RGB', (min(2, len(args.at)) * w, ((len(args.at) + 1) // 2) * h))
        for i, t in enumerate(args.at):
            im = Image.fromarray(r.frame(t)).resize((w, h), Image.Resampling.LANCZOS)
            sheet.paste(im, (i % 2 * w, i // 2 * h))
        with out.open('xb') as f:
            sheet.save(f, 'PNG')
    else:
        encode(r, out.resolve())


if __name__ == '__main__':
    main()
