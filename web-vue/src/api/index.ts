// ── 统一重导出（向后兼容）──
// 新代码推荐直接从领域模块导入: import { fetchVideos } from '@/api/video'
export { default as api } from './client'

export type { HomeData, RecentVideo, RecentAlbum } from './home'
export { fetchHome } from './home'

export type { VideoItem, VideoListParams, VideoListRes, VideoDetail } from './video'
export { fetchVideos, fetchVideoDetail, retagVideo } from './video'

export type { AlbumItem, AlbumListParams, AlbumListRes, AlbumDetail, ImageFileItem, AlbumImagesRes } from './album'
export { fetchAlbums, fetchAlbumDetail, fetchAlbumImages, retagAlbum, fetchNextAlbum } from './album'

export type { TagInfo } from './tag'
export { fetchTags, searchTags, toggleFavorite } from './tag'

export type { SeriesInfo, SeriesDetailItem, SeriesDetail } from './series'
export { fetchSeries, fetchSeriesDetail, addAlbumToSeries, fetchAlbumSeries } from './series'

export { fetchStats, loginApi } from './auth'
