// Orthographic comparison of checked, named GLB triangles in model millimetres.
// No browser, graphics driver, native kernel, or third-party modules.
'use strict'
const fs = require('node:fs')
const SS = 2, W = 1080 * SS, H = 720 * SS, N = W * H

function readMesh(path) {
  const buf = fs.readFileSync(path), parts = new Map()
  let p = 0
  function take(type, count) {
    const a = new type(buf.buffer, buf.byteOffset + p, count)
    p += a.byteLength
    return a
  }
  while (p < buf.length) {
    const [id, n, m] = take(Uint32Array, 3)
    parts.set(id, {id, v: take(Float32Array,n), normals: take(Float32Array,n), f: take(Uint32Array,m)})
  }
  return parts
}

// Check the entire cylindrical wall, independently of facet count or the
// angular position of the seam. Any ambiguity leaves the depth test in place.
function cylinder(part,[axis,cx,cy,r],epsilon) {
  const {v,normals:n,f}=part, x=(axis+1)%3, y=(axis+2)%3
  let lo=Infinity, hi=-Infinity, start=Infinity, end=-Infinity
  // Keep the extra topology pass bounded. Large meshes use ordinary depth.
  const count=v.length/3
  if (count>100000 || f.length>600000) return
  const theta=new Float64Array(count).fill(NaN), index=new Uint32Array(count)
  const points=new Map(), edges=new Set()
  for (let i=0; i<v.length; i+=3) {
    const h=v[i+axis]
    lo=Math.min(lo,h); hi=Math.max(hi,h)
    if (Math.abs(n[i+axis])>1e-6) continue
    const u=n[i+x], w=n[i+y]
    // A bore has the opposite radial normal. A translated or tapered
    // surface, flat, thread or relief does not fit the authored radius.
    const length=Math.hypot(u,w), dx=v[i+x]-cx, dy=v[i+y]-cy
    if (Math.abs(length-1)>1e-5 ||
        Math.hypot(dx-r*u/length,dy-r*w/length)>epsilon/4) return
    // GLB may split the seam. Weld only coincident positions, without a tolerance.
    const key=v[i]+','+v[i+1]+','+v[i+2]
    if (!points.has(key)) points.set(key,i/3)
    index[i/3]=points.get(key)
    theta[i/3]=Math.atan2(dy,dx)
    start=Math.min(start,h); end=Math.max(end,h)
  }
  if (!(start<end)) return
  // Unroll each triangle into (angle, height). Splits and missing facets
  // reduce coverage below one full revolution over the straight interval.
  const tau=2*Math.PI
  function wrap(a) { return a-tau*Math.round(a/tau) }
  function link(a,b) {
    const key=index[a]*count+index[b]
    if (edges.has(key)) return false
    edges.add(key)
    return true
  }
  let area=0
  for (let j=0; j<f.length; j+=3) {
    const i=f[j], k=f[j+1], h=f[j+2]
    const a=theta[i], b=theta[k], c=theta[h]
    const u=v[3*i+axis], w=v[3*k+axis], z=v[3*h+axis]
    if (Number.isNaN(a) && Number.isNaN(b) && Number.isNaN(c)) {
      // All other faces must be at or beyond either end.
      if (Math.max(u,w,z)>start && Math.min(u,w,z)<end) return
      continue
    }
    const da=wrap(b-a), db=wrap(c-a)
    // Reject inward, mixed, degenerate or overly coarse facets.
    const patch=(da*(z-u)-db*(w-u))/2
    if (!(patch>0) || Math.max(Math.abs(da),Math.abs(db),Math.abs(da-db))>1) return
    if (!link(i,k) || !link(k,h) || !link(h,i)) return
    area+=patch
  }
  if (Math.abs(area-tau*(end-start))>=1e-7) return
  // Equal-area omissions and duplicates can cancel. Only the two rims
  // may have edges without a neighbor traversing the edge in reverse.
  for (const key of edges) {
    const a=Math.floor(key/count), b=key%count
    if (edges.has(b*count+a)) continue
    const t=v[3*a+axis]
    if (t!==v[3*b+axis] || (t!==start && t!==end)) return
  }
  return {lo,hi,start,end}
}

function matchCylinders(models, ids, job) {
  for (const id of ids) {
    const spec=job.walls?.[id], a=models[0].get(id), b=models[1].get(id)
    if (!spec || !a || !b) continue
    const old=cylinder(a,spec,job.epsilon), now=cylinder(b,spec,job.epsilon)
    // Require nested extents to preserve the depth test for an axial move.
    if (!old || !now || (old.lo-now.lo)*(old.hi-now.hi)>0) continue
    const start=Math.max(old.start,now.start), end=Math.min(old.end,now.end)
    if (start<end) a.wall=b.wall={axis:spec[0],start,end}
  }
}

// Both sides use the same orthonormal basis and projected extents, including moves.
function fit(models, ids, view, width=W, height=H) {
  const a = view.azimuth, b = view.elevation
  const x = Math.cos(a), y = Math.sin(a), s = Math.sin(b), c = Math.cos(b)
  const right = [-y,x,0], down = [x*s,y*s,-c], eye = [x*c,y*c,s]
  let l = Infinity, r = -Infinity, t = Infinity, d = -Infinity
  for (const model of models) for (const id of ids) {
    if (!model.has(id)) continue
    const {v} = model.get(id)
    for (let i=0; i<v.length; i+=3) {
      const u = right[0]*v[i] + right[1]*v[i+1]
      const w = down[0]*v[i] + down[1]*v[i+1] + down[2]*v[i+2]
      l=Math.min(l,u); r=Math.max(r,u); t=Math.min(t,w); d=Math.max(d,w)
    }
  }
  const scale = view.fill * Math.min(width/Math.max(r-l, .001), height/Math.max(d-t, .001))
  if (!(scale>0 && Number.isFinite(scale))) throw Error('empty frame')
  return {right, down, eye, scale, width, height, epsilon:view.epsilon,
    ox:(width-(l+r)*scale)/2, oy:(height-(t+d)*scale)/2}
}

function frame(N=W*H) {
  return {
    id: new Uint32Array(N), z: new Float64Array(N).fill(-Infinity),
    nx: new Float32Array(N), ny: new Float32Array(N), nz: new Float32Array(N),
    retained: new Uint8Array(N)
  }
}

function project(v, {right:r,down:d,eye:e,scale,ox,oy}, normal) {
  const u = new Float64Array(v.length)
  const k = normal ? 1 : scale
  for (let i=0; i<v.length; i+=3) {
    const x=v[i], y=v[i+1], z=v[i+2]
    u[i]   = (r[0]*x + r[1]*y)*k + (normal ? 0 : ox)
    u[i+1] = (d[0]*x + d[1]*y + d[2]*z)*k + (normal ? 0 : oy)
    u[i+2] = e[0]*x + e[1]*y + e[2]*z
  }
  return u
}

// First pass finds the visible samples. In the second, *any* corresponding
// surface can match, even one covered in the opposite view by a new feature.
function raster(part, view, out, match=false) {
  const {width,height} = view
  const {id,f} = part, v=project(part.v,view,false), normals=project(part.normals,view,true)
  for (let j=0; j<f.length; j+=3) {
    const i=f[j]*3, k=f[j+1]*3, h=f[j+2]*3
    const x=v[i], y=v[i+1], z=v[i+2]
    const {wall}=part, onWall=wall && Math.abs(part.normals[i+wall.axis])<=1e-6
    const l=Math.max(0,Math.ceil(Math.min(x,v[k],v[h])))
    const r=Math.min(width-1,Math.floor(Math.max(x,v[k],v[h])))
    const t=Math.max(0,Math.ceil(Math.min(y,v[k+1],v[h+1])))
    const d=Math.min(height-1,Math.floor(Math.max(y,v[k+1],v[h+1])))
    if (l>r || t>d) continue
    const ax=v[k]-x, ay=v[k+1]-y, bx=v[h]-x, by=v[h+1]-y, det=ax*by-bx*ay
    if (Math.abs(det)<1e-10) continue
    for (let row=t; row<=d; row++) for (let col=l; col<=r; col++) {
      const p=row*width+col
      if (match && (out.id[p]!==id || out.retained[p])) continue
      const a=((col-x)*by-(row-y)*bx)/det, b=((row-y)*ax-(col-x)*ay)/det, c=1-a-b
      if (a < -1e-9 || b < -1e-9 || c < -1e-9) continue
      const depth=c*z+a*v[k+2]+b*v[h+2]
      if (!match && depth<=out.z[p]) continue
      if (match && Math.abs(out.z[p]-depth)>view.epsilon) continue
      const nx=c*normals[i]+a*normals[k]+b*normals[h]
      const ny=c*normals[i+1]+a*normals[k+1]+b*normals[h+1]
      const nz=c*normals[i+2]+a*normals[k+2]+b*normals[h+2]
      const unit=1/(Math.sqrt(nx*nx+ny*ny+nz*nz)||1)
      if (match) {
        // Opposed faces at a shared plane are not the same surface.
        if ((nx*out.nx[p]+ny*out.ny[p]+nz*out.nz[p])*unit>0) out.retained[p]=1
      } else {
        out.z[p]=depth; out.id[p]=id
        out.retained[p]=0
        if (onWall) {
          // Coincidence in the original model along the common axial span.
          // End caps, bevels and extensions still take the normal depth test.
          const t=wall.axis, u=part.v
          const s=c*u[i+t]+a*u[k+t]+b*u[h+t]
          if (s>=wall.start && s<=wall.end) out.retained[p]=1
        }
        out.nx[p]=nx*unit; out.ny[p]=ny*unit; out.nz[p]=nz*unit
      }
    }
  }
}

const neutral=[192,203,213], before=[238,109,71], after=[28,176,162]
const ink=[43,55,67], paper=[246,248,251]
function shade(g, scale, tint, context) {
  const {id,z,nx,ny,nz,retained}=g
  const pixels = Buffer.alloc(3*N/(SS*SS))
  let seen=0
  const adjacent = [-1,1,-W,W]
  const distant = [-7,7,-7*W,7*W,-5-5*W,5-5*W,5+5*W,-5+5*W]
  for (let y=0,q=0; y<H; y+=SS) for (let x=0; x<W; x+=SS) {
    let red=0, green=0, blue=0
    for (let a=0; a<SS; a++) for (let b=0; b<SS; b++) {
      const i=(y+a)*W+x+b
      if (!id[i]) {
        red+=paper[0]; green+=paper[1]; blue+=paper[2]
        continue
      }
      seen++
      const color=retained[i] && retained[i]!==3 ? neutral : tint
      const light=Math.max(0,.62*nz[i]-.37*nx[i]-.69*ny[i])
      const shine=Math.max(0,.90*nz[i]-.21*nx[i]-.38*ny[i])**22
      let brightness=.64 + .39*light + .05*ny[i] + .045*nx[i], line=0
      for (const off of adjacent) {
        const j=i+off
        if (id[i]!==id[j] || Math.abs(z[i]-z[j])*scale>5 ||
            nx[i]*nx[j]+ny[i]*ny[j]+nz[i]*nz[j]<.78) line=.78
      }
      for (const off of distant) {
        const j=i+off
        if (z[j]>z[i]+5/scale && z[j]<z[i]+100/scale &&
            (id[i]!==id[j] || nx[i]*nx[j]+ny[i]*ny[j]+nz[i]*nz[j]<.75)) brightness-=.033
      }
      const fade=context && retained[i]>=2 ? (retained[i]===2 ? .47 : .78) : 0
      const base=brightness*(1-line)*(1-fade), outline=line*(1-fade)
      const spec=43*shine*(1-line)*(1-fade)
      red+=color[0]*base+spec+ink[0]*outline+paper[0]*fade
      green+=color[1]*base+spec+ink[1]*outline+paper[1]*fade
      blue+=color[2]*base+spec+ink[2]*outline+paper[2]*fade
    }
    for (const channel of [red,green,blue]) pixels[q++]=Math.min(255,Math.round(channel/(SS*SS)))
  }
  if (!seen) throw Error('no visible surface')
  return pixels
}

// Search a few low-resolution projections of one solid. Prefer the side
// where a small change inside unchanged outer bounds is most visible.
function closeup(models, ids, job) {
  const [id]=ids, w=144, h=96
  let best=-1, angle=job
  for (const elevation of [.48,1.05,-.48,-1.05]) {
    for (const azimuth of [-2.50,-1.83,-.88,.62,1.31,2.26]) {
      const options={...job,azimuth,elevation}
      const view=fit(models,ids,options,w,h), g=frame(w*h)
      raster(models[1].get(id),view,g)
      raster(models[0].get(id),view,g,true)
      let score=0
      for (let i=0; i<w*h; i++) if (g.id[i] && !g.retained[i]) score++
      if (score>best) {best=score; angle=options}
    }
  }
  return angle
}

function draw(models, job) {
  const ids=new Set(job.ids)
  matchCylinders(models,ids,job)
  const options=job.detail ? closeup(models,ids,job) : job
  const view=fit(models,ids,options)
  fs.writeFileSync('camera.json',JSON.stringify({azimuth:options.azimuth,elevation:options.elevation,
    fill:options.fill, pixels_per_mm:view.scale/SS}))
  for (const side of job.sides) {
    const current=models[side], other=models[1-side], g=frame()
    for (const id of ids) if (current.has(id)) raster(current.get(id),view,g)
    for (const id of ids) if (other.has(id)) raster(other.get(id),view,g,true)
    if (job.context) {
      const otherParts=frame()
      for (const part of current.values()) if (!ids.has(part.id)) raster(part,view,otherParts)
      let visible=0, total=0
      for (let p=0; p<N; p++) if (g.id[p] && !g.retained[p]) {
        total++
        if (otherParts.z[p]<=g.z[p]) visible++
      }
      // A faint projection identifies an edit hidden behind surrounding parts.
      for (let p=0; p<N; p++) if (otherParts.z[p]>g.z[p]) {
        g.retained[p]=visible<total*.2 && g.id[p] && !g.retained[p] ? 3 : 2
        g.id[p]=otherParts.id[p]; g.z[p]=otherParts.z[p]
        g.nx[p]=otherParts.nx[p]; g.ny[p]=otherParts.ny[p]; g.nz[p]=otherParts.nz[p]
      }
    }
    process.stdout.write(shade(g,view.scale,side ? after : before,job.context))
  }
}

const models = ['before.bin','after.bin'].map(readMesh)
draw(models, JSON.parse(fs.readFileSync(0, 'utf8')))
