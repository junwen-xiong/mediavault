<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { fetchHome, type RecentVideo, type RecentAlbum } from '@/api/home'
import { fetchTags, type TagInfo } from '@/api/tag'

const videoCount = ref(0)
const imageCount = ref(0)
const recentVideos = ref<RecentVideo[]>([])
const recentAlbums = ref<RecentAlbum[]>([])
const hotTags = ref<TagInfo[]>([])

onMounted(async () => {
  try {
    const data = await fetchHome()
    videoCount.value = data.video_count
    imageCount.value = data.image_count
    recentVideos.value = data.recent_videos
    recentAlbums.value = data.recent_albums
  } catch { /* ignore */ }
  try {
    const tags = await fetchTags()
    hotTags.value = tags.filter(t => t.count > 5).slice(0, 8)
  } catch { /* ignore */ }
})
</script>

<template>
  <!-- 环境光晕 -->
  <div class="ambient-orb top"></div>
  <div class="ambient-orb bottom-left"></div>
  <div class="ambient-orb bottom-right"></div>

  <div class="main">
    <!-- 入口卡片 -->
    <div class="entries">
      <RouterLink to="/video" class="entry entry-video">
        <div class="icon">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none"><path d="M8 5.5v13l11-6.5L8 5.5z" fill="currentColor"/></svg>
        </div>
        <h2>视频</h2>
        <span class="count">{{ videoCount }} 个视频</span>
      </RouterLink>

      <RouterLink to="/image" class="entry entry-image">
        <div class="icon">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="7" height="7" rx="1.5" fill="currentColor"/><rect x="14" y="3" width="7" height="7" rx="1.5" fill="currentColor"/><rect x="3" y="14" width="7" height="7" rx="1.5" fill="currentColor"/><rect x="14" y="14" width="7" height="7" rx="1.5" fill="currentColor"/></svg>
        </div>
        <h2>图集</h2>
        <span class="count">{{ imageCount }} 个图集</span>
      </RouterLink>

      <RouterLink to="/download" class="entry entry-download">
        <div class="icon">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none"><path d="M12 3v12m0 0l-4.5-4.5M12 15l4.5-4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
        </div>
        <h2>远程下载</h2>
        <span class="count">批量下载并自动入库</span>
      </RouterLink>

      <div class="entry entry-music disabled">
        <div class="icon">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none"><path d="M9 18V6.5l10-2.5v11" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/><circle cx="6.5" cy="18" r="2.5" fill="currentColor"/><circle cx="15.5" cy="15" r="2.5" fill="currentColor"/></svg>
        </div>
        <h2>音乐</h2>
        <span class="hint">即将推出</span>
      </div>
    </div>

    <!-- 分类浏览 -->
    <div v-if="hotTags.length" class="recent-section">
      <h3>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" class="section-icon"><circle cx="12" cy="12" r="3"/><path d="M12 2l2.5 6.5L21 9l-5 4 1.5 7L12 16.5 6.5 20 8 13l-5-4 6.5-.5z"/></svg>
        分类浏览
      </h3>
      <div class="media-row">
        <RouterLink
          v-for="t in hotTags" :key="t.name"
          :to="`/video?tags=${encodeURIComponent(t.name)}&sort=newest`"
          class="tag-card"
          :style="{ borderColor: t.color || '#596880' }"
        >
          <span class="tag-card-name" :style="{ color: t.color || '#a0a0c0' }">{{ t.name }}</span>
          <span class="tag-card-count">{{ t.count }} 个</span>
        </RouterLink>
      </div>
    </div>

    <!-- 最近视频 -->
    <div v-if="recentVideos.length" class="recent-section">
      <h3>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" class="section-icon"><path d="M8 5.5v13l11-6.5L8 5.5z"/></svg>
        最近视频
      </h3>
      <div class="media-row">
        <RouterLink v-for="v in recentVideos" :key="v.id" :to="`/video/${v.id}`" class="media-card video-card">
          <div class="mc-thumb">
            <img v-if="v.has_thumb" :src="v.thumb_url" :alt="v.filename" loading="lazy" />
            <svg v-else width="28" height="28" viewBox="0 0 24 24" class="mc-placeholder video-ph"><path d="M8 5.5v13l11-6.5L8 5.5z" fill="currentColor"/></svg>
          </div>
          <div class="mc-info">
            <div class="mc-name" :title="v.filename">{{ v.filename }}</div>
            <div class="mc-meta">{{ v.duration_str }}</div>
          </div>
        </RouterLink>
      </div>
    </div>

    <!-- 最近图集 -->
    <div v-if="recentAlbums.length" class="recent-section">
      <h3>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" class="section-icon"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
        最近图集
      </h3>
      <div class="media-row">
        <RouterLink v-for="a in recentAlbums" :key="a.id" :to="`/image/${a.id}`" class="media-card album-card">
          <div class="mc-thumb">
            <img v-if="a.has_cover" :src="a.thumb_url" :alt="a.name" loading="lazy" />
            <svg v-else width="28" height="28" viewBox="0 0 24 24" class="mc-placeholder album-ph"><rect x="3" y="3" width="7" height="7" rx="1.5" fill="currentColor"/><rect x="14" y="3" width="7" height="7" rx="1.5" fill="currentColor"/><rect x="3" y="14" width="7" height="7" rx="1.5" fill="currentColor"/><rect x="14" y="14" width="7" height="7" rx="1.5" fill="currentColor"/></svg>
          </div>
          <div class="mc-info">
            <div class="mc-name" :title="a.name">{{ a.name }}</div>
            <div class="mc-meta">{{ a.image_count }} 张</div>
          </div>
        </RouterLink>
      </div>
    </div>

    <!-- 底部统计 -->
    <div class="footer">
      <div class="footer-stats">
        <div class="footer-stat">
          <div class="val">{{ videoCount }}</div>
          <div class="lbl">视频</div>
        </div>
        <div class="footer-stat album-stat">
          <div class="val">{{ imageCount }}</div>
          <div class="lbl">图集</div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 环境光晕 */
.ambient-orb.top {
  width: 500px; height: 500px;
  background: var(--accent);
  top: -200px; left: 50%; transform: translateX(-50%);
  animation: orbBreathe 6s ease-in-out infinite;
}
.ambient-orb.bottom-left {
  width: 400px; height: 400px;
  background: var(--blue);
  bottom: -150px; left: -100px;
  animation: orbBreathe2 8s ease-in-out infinite 2s;
}
.ambient-orb.bottom-right {
  width: 350px; height: 350px;
  background: var(--amber);
  bottom: -100px; right: -80px;
  animation: orbBreathe3 7s ease-in-out infinite 4s;
}
@keyframes orbBreathe {
  0%,100% { opacity: .08; transform: translateX(-50%) scale(1); }
  50%     { opacity: .18; transform: translateX(-50%) scale(1.15); }
}
@keyframes orbBreathe2 {
  0%,100% { opacity: .06; transform: scale(1); }
  50%     { opacity: .15; transform: scale(1.2); }
}
@keyframes orbBreathe3 {
  0%,100% { opacity: .07; transform: scale(1); }
  50%     { opacity: .16; transform: scale(1.1); }
}

.main { flex: 1; display: flex; flex-direction: column; align-items: center; padding: 48px 20px 60px; position: relative; z-index: 1; }

/* 入口卡片 */
.entries { display: flex; gap: 20px; flex-wrap: wrap; justify-content: center; max-width: 900px; width: 100%; }
.entry {
  flex: 1; min-width: 220px; max-width: 280px;
  border-radius: 20px; padding: 40px 28px 36px;
  text-align: center; text-decoration: none; color: var(--text);
  transition: all .4s cubic-bezier(.22,.61,.36,1);
  position: relative; overflow: hidden;
  display: flex; flex-direction: column; align-items: center; gap: 12px;
  animation: cardIn .6s ease both;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid transparent;
}
.entry:nth-child(1) { animation-delay: .1s; }
.entry:nth-child(2) { animation-delay: .2s; }
.entry:nth-child(3) { animation-delay: .3s; }
.entry:nth-child(4) { animation-delay: .4s; }
@keyframes cardIn {
  from { opacity: 0; transform: translateY(30px) scale(.94); }
  to   { opacity: 1; transform: translateY(0) scale(1); }
}
.entry::before {
  content: ""; position: absolute; top: -2px; left: -100%; width: 60%; height: calc(100% + 4px);
  background: linear-gradient(90deg, transparent, rgba(255,255,255,0.06), transparent);
  transform: skewX(-20deg); transition: left .6s; z-index: 2; pointer-events: none;
}
.entry:hover::before { left: 150%; }
.entry::after {
  content: ""; position: absolute; bottom: 0; left: 20%; right: 20%; height: 1px;
  opacity: 0; transition: all .4s; z-index: 2; pointer-events: none;
}
.entry:hover { transform: translateY(-10px) scale(1.02); }
.entry:hover::after { opacity: 1; left: 8%; right: 8%; }
.entry .icon {
  width: 80px; height: 80px; border-radius: 22px;
  display: flex; align-items: center; justify-content: center;
  font-size: 40px; position: relative; z-index: 1;
  transition: all .35s;
}
.entry:hover .icon { transform: scale(1.12); }
.entry h2 { font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 20px); font-weight: 700; position: relative; z-index: 1; }
.entry .count, .entry .hint { font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px); position: relative; z-index: 1; }

/* 视频卡 */
.entry-video {
  background: linear-gradient(160deg, rgba(25,45,100,0.8) 0%, rgba(10,20,50,0.85) 100%);
  border-color: rgba(96,165,250,0.25);
  box-shadow: 0 4px 30px rgba(30,60,130,0.2), inset 0 1px 0 rgba(255,255,255,0.05);
}
.entry-video .icon { background: rgba(96,165,250,0.15); color: var(--blue); box-shadow: 0 0 40px rgba(96,165,250,0.2); }
.entry-video:hover { border-color: var(--blue); box-shadow: 0 24px 70px rgba(0,0,0,.5), 0 0 60px rgba(96,165,250,0.2); }
.entry-video:hover::after { background: linear-gradient(90deg, transparent, var(--blue), transparent); }
.entry-video .count { color: #93c5fd; font-weight: 600; }
.entry-video h2 { color: #bfdbfe; }

/* 图集卡 */
.entry-image {
  background: linear-gradient(160deg, rgba(80,35,15,0.8) 0%, rgba(45,15,10,0.85) 100%);
  border-color: rgba(233,160,64,0.25);
  box-shadow: 0 4px 30px rgba(70,35,10,0.25), inset 0 1px 0 rgba(255,255,255,0.05);
}
.entry-image .icon { background: rgba(233,160,64,0.15); color: var(--amber); box-shadow: 0 0 40px rgba(233,160,64,0.2); }
.entry-image:hover { border-color: var(--amber); box-shadow: 0 24px 70px rgba(0,0,0,.5), 0 0 60px rgba(233,160,64,0.2); }
.entry-image:hover::after { background: linear-gradient(90deg, transparent, var(--amber), transparent); }
.entry-image .count { color: #f0b860; font-weight: 600; }
.entry-image h2 { color: #f0c878; }

/* 远程下载卡 */
.entry-download {
  background: linear-gradient(160deg, rgba(60,30,95,0.8) 0%, rgba(28,12,50,0.85) 100%);
  border-color: rgba(168,85,247,0.25);
  box-shadow: 0 4px 30px rgba(60,20,110,0.25), inset 0 1px 0 rgba(255,255,255,0.05);
}
.entry-download .icon { background: rgba(168,85,247,0.15); color: #a855f7; box-shadow: 0 0 40px rgba(168,85,247,0.2); }
.entry-download:hover { border-color: #a855f7; box-shadow: 0 24px 70px rgba(0,0,0,.5), 0 0 60px rgba(168,85,247,0.2); }
.entry-download:hover::after { background: linear-gradient(90deg, transparent, #a855f7, transparent); }
.entry-download .count { color: #c4a0f5; font-weight: 600; }
.entry-download h2 { color: #d8b4fe; }

/* 音乐卡 */
.entry-music {
  background: linear-gradient(160deg, rgba(8,55,45,0.8) 0%, rgba(3,25,20,0.85) 100%);
  border-color: rgba(0,184,148,0.25);
  box-shadow: 0 4px 30px rgba(8,50,25,0.2), inset 0 1px 0 rgba(255,255,255,0.05);
}
.entry-music .icon { background: rgba(0,184,148,0.15); color: var(--green); box-shadow: 0 0 40px rgba(0,184,148,0.2); }
.entry-music:hover { border-color: var(--green); box-shadow: 0 24px 70px rgba(0,0,0,.5), 0 0 60px rgba(0,184,148,0.2); }
.entry-music:hover::after { background: linear-gradient(90deg, transparent, var(--green), transparent); }
.entry-music .hint { color: #34d399; font-weight: 500; }
.entry-music h2 { color: #6ee7b7; }
.entry.disabled { opacity: .45; pointer-events: none; cursor: default; filter: saturate(.4); }
.entry.disabled:hover { transform: none; box-shadow: none; border-color: rgba(255,255,255,0.1); }
.entry.disabled:hover::before { left: -100%; }
.entry.disabled:hover::after { opacity: 0; }

/* 最近内容行 */
.recent-section { max-width: 900px; width: 100%; margin-top: 40px; animation: fadeUp .7s ease .3s both; }
@keyframes fadeUp { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: translateY(0); } }
.recent-section h3 {
  font-size: 13px; font-weight: 700; letter-spacing: 2px;
  margin-bottom: 14px; display: flex; align-items: center; gap: 10px;
  color: transparent;
  background: linear-gradient(135deg, #c0a8e0 0%, #90b8d8 40%, #98d8b8 70%, #d0c098 100%);
  background-size: 200% 200%;
  -webkit-background-clip: text; background-clip: text;
  animation: logoShimmer 7s ease-in-out infinite 1.5s;
}
.recent-section h3::after { content: ""; flex: 1; height: 1px; background: color-mix(in srgb, #c0a8e0 20%, var(--border)); }
.media-row { display: flex; gap: 10px; overflow-x: auto; padding-bottom: 4px; }
.media-row::-webkit-scrollbar { display: none; }
.media-card {
  flex: 0 0 152px; background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; overflow: hidden; text-decoration: none; color: inherit;
  transition: all .25s;
}
.media-card:hover { transform: translateY(-3px); }
.media-card .mc-thumb {
  width: 100%; height: 96px; background: #0a0f1a;
  display: flex; align-items: center; justify-content: center;
  position: relative;
}
.media-card .mc-thumb img { width: 100%; height: 100%; object-fit: cover; }
.media-card .mc-thumb .mc-placeholder { font-size: 28px; opacity: .3; }
.media-card .mc-info { padding: 9px 10px 10px; }
.media-card .mc-name { font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 11px); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.media-card .mc-meta { font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 10px); margin-top: 3px; }
.video-card:hover { border-color: var(--blue); box-shadow: 0 12px 32px rgba(0,0,0,.4), 0 0 24px rgba(96,165,250,0.12); }
.video-card .mc-name { color: #93c5fd; }
.video-card .mc-meta { color: #6b92b8; }
.video-ph { color: var(--blue); }
.album-card:hover { border-color: var(--amber); box-shadow: 0 12px 32px rgba(0,0,0,.4), 0 0 24px rgba(233,160,64,0.12); }
.album-card .mc-name { color: #f0b860; }
.album-card .mc-meta { color: #a08050; }
.album-ph { color: var(--amber); }

/* 分类标签卡 */
.tag-card {
  flex: 0 0 120px; height: 72px;
  background: var(--card); border: 1px solid;
  border-radius: 12px; text-decoration: none;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px;
  transition: all .25s;
}
.tag-card:hover { transform: translateY(-3px); box-shadow: 0 8px 20px rgba(0,0,0,.3); }
.tag-card-name { font-size: 13px; font-weight: 700; }
.tag-card-count { font-size: 10px; color: var(--text-muted); }

/* 底部统计 */
.footer { text-align: center; margin-top: 52px; animation: fadeUp .7s ease .4s both; }
.footer-stats { display: flex; gap: 40px; justify-content: center; flex-wrap: wrap; }
.footer-stat { text-align: center; }
.footer-stat .val {
  font-family: 'Cinzel Decorative', serif;
  font-size: 40px; font-weight: 900;
  background: linear-gradient(180deg, #ffffff 0%, #c0a8e0 50%, #90b8d8 100%);
  -webkit-background-clip: text; background-clip: text;
  color: transparent;
  filter: drop-shadow(0 0 24px rgba(160,140,200,0.35));
  line-height: 1.1;
}
.album-stat .val {
  background: linear-gradient(180deg, #ffffff 0%, #e0c098 50%, #d0a860 100%);
  -webkit-background-clip: text; background-clip: text;
  filter: drop-shadow(0 0 24px rgba(210,170,96,0.35));
}
.footer-stat .lbl { font-family: var(--mv-font, inherit); font-size: var(--mv-font-size, 13px); color: var(--text-dim); margin-top: 6px; letter-spacing: 2px; text-transform: uppercase; }

@media (max-width: 640px) {
  .entries { flex-direction: column; align-items: center; gap: 14px; }
  .entry { min-width: 100%; max-width: 100%; padding: 32px 20px 28px; }
  .footer-stats { gap: 28px; }
  .footer-stat .val { font-size: 32px; }
  .ambient-orb { display: none; }
}
</style>
