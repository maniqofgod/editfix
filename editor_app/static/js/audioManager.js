// static/js/audioManager.js
import { showToast } from './utils.js';

let globalAudioPreview = null;
let soundcloudModalInstance = null;
let currentScQuery = '';
let currentScPage = 1;

function stopGlobalAudioPreview() {
    if (globalAudioPreview) {
        globalAudioPreview.pause();
        globalAudioPreview.src = '';
        globalAudioPreview = null;
    }
    // Reset semua tombol preview ke state awal
    document.querySelectorAll('.preview-scloud-btn.playing, #preview_library_audio_btn.playing').forEach(btn => {
        btn.classList.remove('playing');
        btn.disabled = false;
        if (btn.id === 'preview_library_audio_btn') {
            btn.innerHTML = '<i class="bi bi-play-circle-fill"></i>';
        } else {
            btn.innerHTML = '<i class="bi bi-play-circle-fill"></i> Preview';
        }
    });
}

async function performSoundCloudSearch(query, page, elements, jsData) {
    const { soundcloudSearchActionButton, soundcloudResultsModalBodyContent, soundcloudResultItemHtmlTemplate, scSearchPreviousPageButton, scSearchNextPageButton, scSearchCurrentPageNumberDisplay, editorForm } = elements;

    console.log(`performSoundCloudSearch called with query: "${query}", page: ${page}`);

    // Tampilkan state loading
    if(page === 1) { // Hanya untuk pencarian baru
        soundcloudSearchActionButton.disabled = true;
        soundcloudSearchActionButton.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Mencari...';
    }
    soundcloudResultsModalBodyContent.innerHTML = '<div class="text-center p-5"><div class="spinner-border text-primary" role="status"></div><p class="mt-3">Mencari di SoundCloud...</p></div>';
    
    try {
        // Ensure query is not empty
        if (!query || query.trim() === '') {
            throw new Error('Search query is empty');
        }
        
        console.log(`Creating FormData with query: "${query}", page: ${page}`);
        const formData = new FormData();
        formData.append('query', query);
        formData.append('page', page);
        
        // Get CSRF token
        const csrfToken = editorForm.querySelector('input[name="csrf_token"]')?.value || '';
        console.log(`CSRF token found: ${csrfToken ? 'Yes' : 'No'}`);
        
        console.log(`Sending request to: ${jsData.searchSoundcloudUrl}`);
        const response = await fetch(jsData.searchSoundcloudUrl, {
            method: 'POST',
            body: formData,
            headers: {
                'X-CSRFToken': csrfToken,
                'X-Requested-With': 'XMLHttpRequest'
            }
        });
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error_message_from_api || `Server error: ${response.status}`);
        }

        console.log("Search results received:", data);
        console.log(`Tracks found: ${data.tracks ? data.tracks.length : 0}`);
        console.log(`Current page: ${data.current_page}, Has next page: ${data.has_next_page}`);

        // Build HTML directly instead of using DOM manipulation
        let resultsHTML = `<div class="alert alert-info mb-3">Ditemukan ${data.tracks ? data.tracks.length : 0} hasil.</div>`;
        
        if (data.tracks && data.tracks.length > 0) {
            resultsHTML += '<div class="list-group list-group-flush">';
            
            data.tracks.forEach(track => {
                console.log(`Processing track: ${track.title} by ${track.uploader}`);
                
                const firstLetter = track.uploader.charAt(0).toUpperCase();
                let thumbnailHTML = '';
                
                if (track.thumbnail && track.thumbnail.trim()) {
                    // Create image with error handling
                    thumbnailHTML = `
                    <div class="sc-thumbnail me-3" data-letter="${firstLetter}">
                        <img src="${track.thumbnail}" alt="Album art" width="60" height="60"
                             class="w-100 h-100" style="object-fit: cover; border-radius: 4px;"
                             onerror="this.onerror=null; this.style.display='none'; this.parentNode.classList.add('no-image');">
                    </div>`;
                } else {
                    thumbnailHTML = `<div class="sc-thumbnail me-3 no-image" data-letter="${firstLetter}"></div>`;
                }
                
                resultsHTML += `
                <div class="soundcloud-track-item list-group-item list-group-item-action">
                    <div class="d-flex w-100 align-items-center">
                        ${thumbnailHTML}
                        <div class="track-info flex-grow-1 me-3">
                            <h6 class="track-title mb-0 text-truncate">${track.title}</h6>
                            <small class="track-uploader text-muted d-block text-truncate">oleh ${track.uploader}</small>
                            <small class="track-duration text-muted d-block"><i class="bi bi-clock me-1"></i><span>${track.duration_string}</span></small>
                        </div>
                        <div class="track-actions d-flex flex-column gap-1">
                            <button type="button" class="btn btn-sm btn-outline-info preview-scloud-btn" data-webpage-url="${track.webpage_url}">
                                <i class="bi bi-play-circle-fill"></i> Preview
                            </button>
                            <button type="button" class="btn btn-sm btn-primary select-scloud-btn"
                                data-track-url="${track.webpage_url}"
                                data-track-title="${track.title}"
                                data-track-artist="${track.uploader}">
                                <i class="bi bi-check-circle-fill"></i> Pilih
                            </button>
                        </div>
                    </div>
                </div>`;
            });
            
            resultsHTML += '</div>';
        } else {
            resultsHTML += '<p class="text-center text-muted p-4">Tidak ada hasil ditemukan untuk pencarian ini.</p>';
        }
        
        // Set the HTML directly
        soundcloudResultsModalBodyContent.innerHTML = resultsHTML;
        
        // Update pagination state
        currentScQuery = query;
        currentScPage = data.current_page;
        scSearchCurrentPageNumberDisplay.textContent = currentScPage;
        
        // Store the current query in a data attribute for easier access
        if (scSearchNextPageButton) {
            scSearchNextPageButton.dataset.currentQuery = query;
        }
        if (scSearchPreviousPageButton) {
            scSearchPreviousPageButton.dataset.currentQuery = query;
        }
        
        // Update pagination button states
        scSearchPreviousPageButton.disabled = currentScPage <= 1;
        scSearchNextPageButton.disabled = !data.has_next_page;
        
        // Make sure the Next button is visible and properly styled
        scSearchNextPageButton.classList.remove('d-none');
        if (!scSearchNextPageButton.disabled) {
            console.log("Next page button enabled");
            scSearchNextPageButton.classList.remove('btn-outline-secondary');
            scSearchNextPageButton.classList.add('btn-primary');
        } else {
            console.log("Next page button disabled");
            scSearchNextPageButton.classList.remove('btn-primary');
            scSearchNextPageButton.classList.add('btn-outline-secondary');
        }

    } catch (error) {
        console.error("SoundCloud search failed:", error);
        soundcloudResultsModalBodyContent.innerHTML = `<p class="text-center text-danger p-3">Terjadi Kesalahan: ${error.message}</p>`;
        scSearchPreviousPageButton.disabled = true;
        scSearchNextPageButton.disabled = true;
    } finally {
        if (soundcloudSearchActionButton) {
            soundcloudSearchActionButton.disabled = false;
            soundcloudSearchActionButton.innerHTML = '<i class="bi bi-search"></i> Cari';
        }
    }
}


export function initializeAudioManager(elements, jsData) {
    const {
        soundcloudSearchQueryInput, soundcloudSearchActionButton, soundcloudResultsModalBootstrapEl,
        soundcloudResultsModalBodyContent, scSearchPreviousPageButton, scSearchNextPageButton,
        sharedAudioLibrarySelector, previewSharedLibraryAudioButton,
        hiddenSoundcloudUrlInput, soundcloudSelectedTrackDisplay, editorForm
    } = elements;
    

    if (!soundcloudResultsModalBootstrapEl) {
        console.warn("AudioManager: SoundCloud modal element not found.");
        return;
    }
    soundcloudModalInstance = new bootstrap.Modal(soundcloudResultsModalBootstrapEl);
    soundcloudResultsModalBootstrapEl.addEventListener('hidden.bs.modal', stopGlobalAudioPreview);

    const handleSearch = (e) => {
        e.preventDefault();
        const query = soundcloudSearchQueryInput.value.trim();
        if (!query) {
            showToast("Masukkan kata kunci pencarian.", "warning");
            return;
        }
        currentScPage = 1; // Reset for new search
        soundcloudModalInstance.show();
        performSoundCloudSearch(query, currentScPage, elements, jsData);
    };

    if (soundcloudSearchActionButton) {
        // To prevent duplicate listeners, we remove the old one and add a new one.
        soundcloudSearchActionButton.removeEventListener('click', handleSearch);
        soundcloudSearchActionButton.addEventListener('click', handleSearch);
    } else {
        console.error("SoundCloud search button not found in the DOM");
    }

    const handlePagination = (direction) => {
        if (!currentScQuery) {
            showToast("Terjadi kesalahan: Query pencarian kosong.", "danger");
            return;
        }
        const newPage = currentScPage + direction;
        if (newPage < 1) return;
        performSoundCloudSearch(currentScQuery, newPage, elements, jsData);
    };

    scSearchPreviousPageButton.addEventListener('click', (e) => {
        e.preventDefault();
        if (!scSearchPreviousPageButton.disabled) handlePagination(-1);
    });

    scSearchNextPageButton.addEventListener('click', (e) => {
        e.preventDefault();
        if (!scSearchNextPageButton.disabled) handlePagination(1);
    });
    
    soundcloudResultsModalBodyContent.addEventListener('click', async (e) => {
        const button = e.target.closest('button.btn');
        if (!button) return;

        if (button.classList.contains('select-scloud-btn')) {
            // Simpan URL track
            hiddenSoundcloudUrlInput.value = button.dataset.trackUrl;
            
            // Simpan judul dan artis track ke hidden input fields
            const trackTitleInput = document.getElementById('soundcloud_track_title_form_input');
            const trackArtistInput = document.getElementById('soundcloud_track_artist_form_input');
            
            if (trackTitleInput) trackTitleInput.value = button.dataset.trackTitle;
            if (trackArtistInput) trackArtistInput.value = button.dataset.trackArtist;
            
            // Simpan juga sebagai data attributes pada hidden input (sebagai backup)
            hiddenSoundcloudUrlInput.dataset.trackTitle = button.dataset.trackTitle;
            hiddenSoundcloudUrlInput.dataset.trackArtist = button.dataset.trackArtist;
            
            // Tampilkan informasi track yang dipilih
            soundcloudSelectedTrackDisplay.textContent = `Terpilih: ${button.dataset.trackTitle} - ${button.dataset.trackArtist}`;
            soundcloudSelectedTrackDisplay.classList.remove('d-none');
            
            // Tampilkan notifikasi
            showToast(`"${button.dataset.trackTitle}" oleh ${button.dataset.trackArtist} dipilih.`, "success");
            
            // Tutup modal
            if (soundcloudModalInstance) soundcloudModalInstance.hide();
        }
        
        if (button.classList.contains('preview-scloud-btn')) {
            const url = button.dataset.webpageUrl;
            if (globalAudioPreview && globalAudioPreview.dataset.currentUrl === url && !globalAudioPreview.paused) {
                stopGlobalAudioPreview();
                return;
            }
            
            stopGlobalAudioPreview();
            button.disabled = true;
            button.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
            
            try {
                const formData = new FormData();
                formData.append('url', url);
                const res = await fetch(jsData.getStreamUrl, { 
                    method: 'POST', body: formData,
                    headers: { 'X-CSRFToken': editorForm.querySelector('input[name="csrf_token"]')?.value || '' }
                });
                const data = await res.json();
                if (res.ok && data.stream_url) {
                    globalAudioPreview = new Audio(data.stream_url);
                    globalAudioPreview.dataset.currentUrl = url;
                    await globalAudioPreview.play();
                    button.classList.add('playing');
                    button.innerHTML = '<i class="bi bi-stop-circle-fill"></i> Stop';
                    globalAudioPreview.onended = stopGlobalAudioPreview;
                } else {
                    showToast(data.error || 'Gagal mendapatkan URL stream.', 'danger');
                    button.innerHTML = '<i class="bi bi-play-circle-fill"></i> Preview';
                }
            } catch (error) {
                showToast('Gagal menghubungi server untuk preview.', 'danger');
                button.innerHTML = '<i class="bi bi-play-circle-fill"></i> Preview';
            } finally {
                if (!button.classList.contains('playing')) {
                    button.disabled = false;
                }
            }
        }
    });

    if (previewSharedLibraryAudioButton && sharedAudioLibrarySelector) {
        previewSharedLibraryAudioButton.addEventListener('click', function() {
            const selectedOption = sharedAudioLibrarySelector.options[sharedAudioLibrarySelector.selectedIndex];
            const path = selectedOption?.dataset.path;
            if (!path) return;
            if (globalAudioPreview && globalAudioPreview.src.endsWith(path) && !globalAudioPreview.paused) {
                stopGlobalAudioPreview();
                return;
            }
            stopGlobalAudioPreview();
            globalAudioPreview = new Audio(path);
            this.innerHTML = '<i class="bi bi-stop-circle-fill"></i>';
            this.classList.add('playing');
            globalAudioPreview.play().catch(err => stopGlobalAudioPreview());
            globalAudioPreview.onended = stopGlobalAudioPreview;
            globalAudioPreview.onerror = () => { showToast("Gagal memutar audio dari pustaka.", "danger"); stopGlobalAudioPreview(); };
        });
        sharedAudioLibrarySelector.addEventListener('change', () => {
            stopGlobalAudioPreview();
            previewSharedLibraryAudioButton.disabled = !sharedAudioLibrarySelector.value;
        });
    }
    
    // Helper functions for time format validation and conversion
    const validateTimeFormat = (input) => {
        if (!input || input.trim() === '') return true; // Empty is valid (no trim)
        
        // Accept mm:ss format
        if (/^\d{1,2}:\d{2}$/.test(input)) return true;
        
        // Accept seconds format (just numbers)
        if (/^\d+(\.\d+)?$/.test(input)) return true;
        
        return false;
    };
    
    const timeToSeconds = (timeStr) => {
        if (!timeStr || timeStr.trim() === '') return null;
        
        if (timeStr.includes(':')) {
            const [minutes, seconds] = timeStr.split(':').map(Number);
            return minutes * 60 + seconds;
        }
        
        return parseFloat(timeStr);
    };
    
    // Initialize regular audio trimming functionality
    const audioTrimStart = editorForm.elements['audio_trim_start'];
    const audioTrimEnd = editorForm.elements['audio_trim_end'];
    
    if (audioTrimStart && audioTrimEnd) {
        // Add event listeners for time input validation
        [audioTrimStart, audioTrimEnd].forEach(input => {
            input.addEventListener('blur', function() {
                const value = this.value.trim();
                if (value === '') return; // Empty is valid
                
                if (!validateTimeFormat(value)) {
                    showToast('Format waktu tidak valid. Gunakan mm:ss atau detik.', 'warning');
                    this.value = '';
                    return;
                }
                
                // If both start and end are filled, validate that end > start
                if (audioTrimStart.value && audioTrimEnd.value) {
                    const startSec = timeToSeconds(audioTrimStart.value);
                    const endSec = timeToSeconds(audioTrimEnd.value);
                    
                    if (startSec !== null && endSec !== null && startSec >= endSec) {
                        showToast('Waktu akhir harus lebih besar dari waktu mulai.', 'warning');
                        this.value = '';
                    }
                }
            });
        });
    }
    
    // Volume control for original video
    const volumeSlider = editorForm.elements['original_video_volume'];
    const volumeValueDisplay = document.getElementById('original_video_volume_value');

    if (volumeSlider && volumeValueDisplay) {
        const updateVolumeDisplay = () => {
            volumeValueDisplay.textContent = `${volumeSlider.value}%`;
        };

        volumeSlider.addEventListener('input', updateVolumeDisplay);
        
        updateVolumeDisplay(); // Inisialisasi saat halaman dimuat
    }

    // --- LOGIKA BARU UNTUK VOLUME PRESET ---
    const mixVolumeModeManual = editorForm.elements['mix_volume_mode_manual'];
    const mixVolumeModeAuto = editorForm.elements['mix_volume_mode_auto'];
    const manualMixControls = document.getElementById('manual-mix-volume-controls');
    const autoMixControls = document.getElementById('auto-mix-volume-controls');
    const mixVolumePreset = editorForm.elements['mix_volume_preset'];
    const originalVolumeMixInput = editorForm.elements['original_video_volume_mix'];
    const bgmVolumeMixInput = editorForm.elements['bgm_volume_mix_percent'];

    const updateMixVolumeControls = () => {
        if (mixVolumeModeAuto.checked) {
            manualMixControls.classList.add('d-none');
            autoMixControls.classList.remove('d-none');
            updateVolumesFromPreset(); // Panggil saat beralih ke mode preset
        } else {
            manualMixControls.classList.remove('d-none');
            autoMixControls.classList.add('d-none');
        }
    };

    const updateVolumesFromPreset = () => {
        const selectedPreset = mixVolumePreset.value;
        const parts = selectedPreset.split('_');
        if (parts.length === 4) {
            const originalVol = parts[1];
            const bgmVol = parts[3];
            originalVolumeMixInput.value = originalVol;
            bgmVolumeMixInput.value = bgmVol;
        }
    };

    if (mixVolumeModeManual && mixVolumeModeAuto) {
        mixVolumeModeManual.addEventListener('change', updateMixVolumeControls);
        mixVolumeModeAuto.addEventListener('change', updateMixVolumeControls);
    }

    if (mixVolumePreset) {
        mixVolumePreset.addEventListener('change', updateVolumesFromPreset);
    }

    // Inisialisasi state kontrol volume mix saat halaman dimuat
    updateMixVolumeControls();
    
    console.log("[AudioManager] Initialized.");
}
