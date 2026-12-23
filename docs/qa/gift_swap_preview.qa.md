# FFprobe/FFmpeg validation: `gift_swap_preview.mp4`

Mode **preview**, result **PASS**.

| Area | Observed |
|---|---|
| container | format: mov,mp4,m4a,3gp,3g2,mj2, brand: isom, size_mb: 6.66, bit_rate_kbps: 888, duration: 60.0 |
| video | codec: h264, profile: High, pix_fmt: yuv420p, size: 540x960, r_frame_rate: 15, avg_frame_rate: 15.0, frames: 900, duration: 60.0, level: 31 |
| timing | packets: 900, first_pts: 0.0, step_min: 0.0666659999999979, step_max: 0.06666700000000247 |
| audio_stream | codec: aac, sample_rate: 48000, channels: 2, bit_rate_kbps: 192, duration: 59.975, av_drift_s: -0.025 |
| picture | decoded_frames: 900, mean_luma: 161.9, black_frames: 0, longest_still_s: 0.0, longest_still_ends_s: 0.0, flash_frames: [], mean_change: 8.98 |
| audio | integrated: -13.9, lra: 25.0, true_peak: -1.7, sample_peak_dbfs: -1.69, clipped_samples: 0, silences: [] |
| sync | measured: 11, worst_ms: 66.0, median_ms: 6.0 |

No issues.
