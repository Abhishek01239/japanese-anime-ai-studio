# FFprobe/FFmpeg validation: `last_slice_production.mp4`

Mode **production**, result **PASS**.

| Area | Observed |
|---|---|
| container | format: mov,mp4,m4a,3gp,3g2,mj2, brand: isom, size_mb: 16.67, bit_rate_kbps: 2223, duration: 60.0 |
| video | codec: h264, profile: High, pix_fmt: yuv420p, size: 1080x1920, r_frame_rate: 30, avg_frame_rate: 30.0, frames: 1800, duration: 60.0, level: 40 |
| timing | packets: 1800, first_pts: 0.0, step_min: 0.03333299999999895, step_max: 0.03333400000000353 |
| audio_stream | codec: aac, sample_rate: 48000, channels: 2, bit_rate_kbps: 192, duration: 60.0, av_drift_s: 0.0 |
| picture | decoded_frames: 1800, mean_luma: 172.5, black_frames: 0, longest_still_s: 0.2, longest_still_ends_s: 38.07, flash_frames: [121], mean_change: 7.45 |
| audio | integrated: -14.0, lra: 22.9, true_peak: -1.7, sample_peak_dbfs: -1.73, clipped_samples: 0, silences: [] |
| sync | measured: 12, worst_ms: 17.0, median_ms: 6.5 |

Issues:
- **MEDIUM** (picture): 1 picture blips to review by eye (a jump that snaps back within 3 frames: a glitch, or a comic jolt), at 4.03s
