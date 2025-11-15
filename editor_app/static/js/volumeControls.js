// static/js/volumeControls.js
// Menangani interaksi UI untuk kontrol volume (manual dan preset)

document.addEventListener('DOMContentLoaded', function() {
    initVolumeControls();
});

function initVolumeControls() {
    // Kontrol volume untuk mode "Gunakan Audio Asli Video"
    const volumeModeManual = document.getElementById('volume_mode_manual');
    const volumeModeAuto = document.getElementById('volume_mode_auto');
    const manualVolumeControls = document.getElementById('manual-volume-controls');
    const autoVolumeControls = document.getElementById('auto-volume-controls');
    const originalAudioVolume = document.getElementById('original_audio_volume');
    const volumePreset = document.getElementById('volume_preset');

    // Kontrol volume untuk mode "Ganti / Campur dengan Sumber Lain"
    const mixVolumeModeManual = document.getElementById('mix_volume_mode_manual');
    const mixVolumeModeAuto = document.getElementById('mix_volume_mode_auto');
    const manualMixVolumeControls = document.getElementById('manual-mix-volume-controls');
    const autoMixVolumeControls = document.getElementById('auto-mix-volume-controls');
    const originalAudioVolumeMix = document.getElementById('original_audio_volume_mix_percent_input');
    const bgmVolumeMix = document.getElementById('bgm_volume_mix_percent_input');
    const mixVolumePreset = document.getElementById('mix_volume_preset');

    // Toggle kontrol volume untuk mode "Gunakan Audio Asli Video"
    if (volumeModeManual && volumeModeAuto) {
        volumeModeManual.addEventListener('change', function() {
            if (this.checked) {
                manualVolumeControls.classList.remove('d-none');
                autoVolumeControls.classList.add('d-none');
                // Enable manual volume input when manual mode is selected
                if (originalAudioVolume) {
                    originalAudioVolume.disabled = false;
                }
            }
        });

        volumeModeAuto.addEventListener('change', function() {
            if (this.checked) {
                manualVolumeControls.classList.add('d-none');
                autoVolumeControls.classList.remove('d-none');
                // Disable manual volume input when auto mode is selected
                if (originalAudioVolume) {
                    originalAudioVolume.disabled = true;
                }
            }
        });

        // Handle preset selection untuk mode "Gunakan Audio Asli Video"
        if (volumePreset && originalAudioVolume) {
            volumePreset.addEventListener('change', function() {
                const selectedValue = this.value;
                const [type, origValue] = selectedValue.split('_');
                
                // Update nilai volume audio asli
                originalAudioVolume.value = origValue;
            });
        }
    }

    // Toggle kontrol volume untuk mode "Ganti / Campur dengan Sumber Lain"
    if (mixVolumeModeManual && mixVolumeModeAuto) {
        mixVolumeModeManual.addEventListener('change', function() {
            if (this.checked) {
                manualMixVolumeControls.classList.remove('d-none');
                autoMixVolumeControls.classList.add('d-none');
                // Enable manual volume inputs when manual mode is selected
                if (originalAudioVolumeMix) {
                    originalAudioVolumeMix.disabled = false;
                }
                if (bgmVolumeMix) {
                    bgmVolumeMix.disabled = false;
                }
            }
        });

        mixVolumeModeAuto.addEventListener('change', function() {
            if (this.checked) {
                manualMixVolumeControls.classList.add('d-none');
                autoMixVolumeControls.classList.remove('d-none');
                // Disable manual volume inputs when auto mode is selected
                if (originalAudioVolumeMix) {
                    originalAudioVolumeMix.disabled = true;
                }
                if (bgmVolumeMix) {
                    bgmVolumeMix.disabled = true;
                }
            }
        });

        // Handle preset selection untuk mode "Ganti / Campur dengan Sumber Lain"
        if (mixVolumePreset && originalAudioVolumeMix && bgmVolumeMix) {
            mixVolumePreset.addEventListener('change', function() {
                const selectedValue = this.value;
                const [type, origValue, bgmType, bgmValue] = selectedValue.split('_');
                
                // Update nilai volume
                originalAudioVolumeMix.value = origValue;
                bgmVolumeMix.value = bgmValue;
            });
        }
    }

    // Set initial state for volume inputs based on selected mode
    if (volumeModeAuto && volumeModeAuto.checked && originalAudioVolume) {
        originalAudioVolume.disabled = true;
    }
    
    if (mixVolumeModeAuto && mixVolumeModeAuto.checked) {
        if (originalAudioVolumeMix) originalAudioVolumeMix.disabled = true;
        if (bgmVolumeMix) bgmVolumeMix.disabled = true;
    }

    console.log("[VolumeControls] Initialized.");
}

// Export fungsi untuk digunakan di file lain jika diperlukan
export { initVolumeControls };