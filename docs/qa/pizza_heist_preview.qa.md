# FFprobe/FFmpeg validation: `pizza_heist_preview.mp4`

Mode **preview**, result **PASS**.

| Area | Observed |
|---|---|
| container | format: mov,mp4,m4a,3gp,3g2,mj2, brand: isom, size_mb: 6.11, bit_rate_kbps: 818, duration: 59.733333 |
| video | codec: h264, profile: High, pix_fmt: yuv420p, size: 540x960, r_frame_rate: 15, avg_frame_rate: 15.0, frames: 896, duration: 59.733333, level: 31 |
| timing | packets: 896, first_pts: 0.0, step_min: 0.0666659999999979, step_max: 0.06666700000000247 |
| audio_stream | codec: aac, sample_rate: 48000, channels: 2, bit_rate_kbps: 192, duration: 59.733, av_drift_s: -0.0003 |
| picture | decoded_frames: 896, mean_luma: 173.0, black_frames: 0, longest_still_s: 0.0, longest_still_ends_s: 0.0, flash_frames: [], mean_change: 12.04 |
| audio | integrated: -14.1, lra: 19.2, true_peak: -2.2, sample_peak_dbfs: -2.24, clipped_samples: 0, silences: [] |
| sync | measured: 10, worst_ms: 18.0, median_ms: 6.0 |

No issues.
