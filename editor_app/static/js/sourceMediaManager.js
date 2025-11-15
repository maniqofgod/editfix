// static/js/sourceMediaManager.js
// Mengelola unggahan, daftar, dan interaksi pada panel "Video Sumber Saya".
import { showToast } from './utils.js';

let bsVideoPreviewModal; // Instance Modal Bootstrap

// Memperbarui tombol aksi & status pada satu item SMI
function updateSmiItemActions(itemDiv, smiData, jsData) {
    const actionsContainer = itemDiv.querySelector('.smi-actions');
    if (!actionsContainer) return;

    actionsContainer.innerHTML = ''; // Hapus aksi lama

    let statusText = (smiData.status || '').replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
    let statusBadgeClass = 'bg-secondary';
    let iconClass = 'bi-question-circle-fill';
    let spinClass = '';

    switch(smiData.status) {
        case 'success': statusBadgeClass = 'bg-success'; iconClass = 'bi-check-circle-fill'; break;
        case 'failed_processing':
        case 'failed_to_queue': statusBadgeClass = 'bg-danger'; iconClass = 'bi-x-octagon-fill'; statusText = "Gagal"; break;
        case 'failed_file_missing': statusBadgeClass = 'bg-danger'; iconClass = 'bi-file-earmark-x-fill'; statusText = "File Hilang"; break;
        case 'uploaded': statusBadgeClass = 'bg-warning text-dark'; iconClass = 'bi-cloud-arrow-up-fill'; statusText = "Siap Proses"; break;
        case 'queued': statusBadgeClass = 'bg-info text-dark'; iconClass = 'bi-hourglass-split'; spinClass = 'spin-icon'; break; 
        case 'processing': statusBadgeClass = 'bg-primary'; iconClass = 'bi-gear-fill'; spinClass = 'spin-icon'; break;
    }
    
    actionsContainer.innerHTML += `<span class="badge ${statusBadgeClass} me-1 status-badge-smi" title="Status: ${statusText}"><i class="bi ${iconClass} ${spinClass} me-1"></i>${statusText}</span>`;

    const canRetry = (smiData.status && smiData.status.startsWith('failed') && Boolean(smiData.file_exists_on_server));
    const canPreview = Boolean(smiData.file_exists_on_server);
    const canDelete = !['processing', 'queued'].includes(smiData.status);

    if (canRetry) {
        actionsContainer.innerHTML += `<button type="button" class="btn btn-outline-info btn-sm retry-smi-btn" title="Coba Proses Ulang"><i class="bi bi-arrow-clockwise"></i></button>`;
    }
    if (canPreview) {
        actionsContainer.innerHTML += `<button type="button" class="btn btn-outline-primary btn-sm preview-smi-btn" data-filename="${smiData.display_filename || smiData.original_filename}" title="Preview Video"><i class="bi bi-play-circle-fill"></i></button>`;
    }
    if (canDelete) {
        actionsContainer.innerHTML += `<button type="button" class="btn btn-outline-danger btn-sm delete-smi-btn" title="Hapus File"><i class="bi bi-trash3-fill"></i></button>`;
    }
}

// Menambah atau memperbarui item SMI di UI.
export function addOrUpdateSourceMedia(smiData, elements) {
    const { sourceMediaItemsListContainer, sourceMediaItemHtmlTemplate, jsData } = elements;
    if (!sourceMediaItemsListContainer || !sourceMediaItemHtmlTemplate) return;

    if (smiData.status === 'success') {
        const existingItem = sourceMediaItemsListContainer.querySelector(`.source-media-item[data-smi-id="${smiData.id}"]`);
        if (existingItem) existingItem.remove();
        if (sourceMediaItemsListContainer.children.length === 0 || 
            (sourceMediaItemsListContainer.children.length === 1 && sourceMediaItemsListContainer.children[0].id === 'no-source-media-message')) {
            sourceMediaItemsListContainer.innerHTML = '<p id="no-source-media-message" class="text-muted small p-3 text-center">Belum ada video sumber aktif.</p>';
        }
        return;
    }
    
    document.getElementById('no-source-media-message')?.remove();

    let itemDiv = sourceMediaItemsListContainer.querySelector(`.source-media-item[data-smi-id="${smiData.id}"]`);
    if (!itemDiv) {
        itemDiv = sourceMediaItemHtmlTemplate.content.firstElementChild.cloneNode(true);
        sourceMediaItemsListContainer.prepend(itemDiv);
    }

    itemDiv.dataset.smiId = smiData.id;
    itemDiv.dataset.filename = (smiData.display_filename || smiData.original_filename).toLowerCase();
    itemDiv.dataset.statusExplicit = smiData.status;
    itemDiv.dataset.fileExists = smiData.file_exists_on_server ? 'true' : 'false';
    
    const checkbox = itemDiv.querySelector('.source-media-checkbox');
    checkbox.value = smiData.id;
    checkbox.id = `smi-check-${smiData.id}`;
    checkbox.disabled = !(Boolean(smiData.file_exists_on_server)) || ['processing', 'queued'].includes(smiData.status);
    
    const label = itemDiv.querySelector('label.form-check-label');
    label.setAttribute('for', `smi-check-${smiData.id}`);
    const displayFilename = smiData.display_filename || smiData.original_filename;
    label.title = `${displayFilename} (${smiData.size_str || 'N/A'})`;
    label.innerHTML = `${displayFilename} <small class="text-muted">(${(smiData.size_str || 'N/A')})</small>`;
    
    updateSmiItemActions(itemDiv, smiData, jsData);
}

// Fungsi baru untuk mengisi dropdown video untuk split screen
export function populateSplitScreenVideoSelectors() {
    const leftSelect = document.getElementById('split_video_left_select');
    const rightSelect = document.getElementById('split_video_right_select');
    const overlaySelect = document.getElementById('overlay_video_select');

    if (!leftSelect || !rightSelect || !overlaySelect) return;

    // Simpan nilai yang sedang dipilih
    const selectedValues = {
        left: leftSelect.value,
        right: rightSelect.value,
        overlay: overlaySelect.value
    };

    // Hapus opsi lama
    leftSelect.innerHTML = '<option value="" selected>-- Pilih Video --</option>';
    rightSelect.innerHTML = '<option value="" selected>-- Pilih Video --</option>';
    overlaySelect.innerHTML = '<option value="" selected>-- Pilih Video --</option>';

    // Ambil semua item media sumber yang valid (punya file)
    const sourceItems = document.querySelectorAll('.source-media-item[data-file-exists="true"]');
    
    sourceItems.forEach(item => {
        const smiId = item.dataset.smiId;
        const filename = item.dataset.filename;
        if (smiId && filename) {
            const option = new Option(filename, smiId);
            leftSelect.add(option.cloneNode(true));
            rightSelect.add(option.cloneNode(true));
            overlaySelect.add(option.cloneNode(true));
        }
    });

    // Kembalikan nilai yang dipilih jika masih ada
    leftSelect.value = selectedValues.left;
    rightSelect.value = selectedValues.right;
    overlaySelect.value = selectedValues.overlay;
}


function handleAjaxUpload(file, elements) {
    const { uploadProgressDisplayArea, uploadFilenameTextProgress, uploadProgressBarElement, editorForm, jsData } = elements;
    
    uploadProgressDisplayArea.style.display = 'block';
    uploadFilenameTextProgress.textContent = `Mengunggah: ${file.name}`;
    uploadProgressBarElement.style.width = '0%';
    uploadProgressBarElement.className = 'progress-bar progress-bar-striped progress-bar-animated bg-primary';

    const formData = new FormData();
    formData.append('source_video_file', file);
    
    const xhr = new XMLHttpRequest();
    xhr.open('POST', jsData.uploadSourceVideoUrl, true);
    xhr.setRequestHeader('X-CSRFToken', editorForm.querySelector('input[name="csrf_token"]')?.value || '');

    xhr.upload.onprogress = e => {
        if (e.lengthComputable) {
            uploadProgressBarElement.style.width = `${Math.round((e.loaded / e.total) * 100)}%`;
        }
    };

    xhr.onload = () => {
        uploadProgressBarElement.classList.remove('progress-bar-animated');
        let toastType = 'danger'; let toastMessage = 'Gagal unggah: Error tidak diketahui.';
        if (xhr.status >= 200 && xhr.status < 300) {
            try {
                const result = JSON.parse(xhr.responseText);
                if (result.status === 'success' && result.smi) {
                    addOrUpdateSourceMedia(result.smi, elements);
                    toastMessage = result.message; toastType = 'success';
                    uploadProgressBarElement.classList.replace('bg-primary', 'bg-success');
                    // Beri tahu bagian lain dari aplikasi bahwa daftar media telah diperbarui
                    document.dispatchEvent(new CustomEvent('sourceMediaUpdated'));
                } else {
                    toastMessage = result.message || 'Gagal unggah: Respons server tidak valid.';
                    uploadProgressBarElement.classList.replace('bg-primary', 'bg-danger');
                }
            } catch (e) {
                 toastMessage = 'Gagal memproses respons server.';
                 uploadProgressBarElement.classList.replace('bg-primary', 'bg-danger');
            }
        } else {
            try { toastMessage = JSON.parse(xhr.responseText).message || `Error Server: ${xhr.status}`; } catch (e) {}
            uploadProgressBarElement.classList.replace('bg-primary', 'bg-danger');
        }
        showToast(toastMessage, toastType);
        setTimeout(() => { uploadProgressDisplayArea.style.display = 'none'; }, 4000);
    };
    xhr.onerror = () => {
        showToast('Kesalahan jaringan saat mengunggah.', 'danger');
        uploadProgressBarElement.classList.replace('bg-primary', 'bg-danger');
        setTimeout(() => { uploadProgressDisplayArea.style.display = 'none'; }, 4000);
    };
    xhr.send(formData);
}

export function initializeSourceMediaManager(elements, jsData) {
    const { ajaxVideoUploadInput, sourceMediaItemsListContainer, sourceMediaFilterInputElement, videoPreviewModalBootstrapEl, videoPlayerInModal, videoPreviewModalLabelTitle, editorForm } = elements;

    if (videoPreviewModalBootstrapEl && !bsVideoPreviewModal) {
        bsVideoPreviewModal = new bootstrap.Modal(videoPreviewModalBootstrapEl);
        videoPreviewModalBootstrapEl.addEventListener('hidden.bs.modal', () => {
            videoPlayerInModal.pause();
            videoPlayerInModal.removeAttribute('src');
            videoPlayerInModal.load();
        });
    }

    if (ajaxVideoUploadInput) {
        ajaxVideoUploadInput.addEventListener('change', async function(e) {
            if (e.target.files.length === 0) return;
            for (const file of e.target.files) {
                handleAjaxUpload(file, elements);
                await new Promise(resolve => setTimeout(resolve, 200));
            }
            e.target.value = '';
        });
    }

    if (sourceMediaItemsListContainer) {
        // Pasang listener untuk event 'sourceMediaUpdated'
        document.addEventListener('sourceMediaUpdated', populateSplitScreenVideoSelectors);

        // [PERBAIKAN] Jalankan update aksi untuk item yang sudah ada di DOM
        sourceMediaItemsListContainer.querySelectorAll('.source-media-item').forEach(itemDiv => {
            const smiData = {
                id: itemDiv.dataset.smiId,
                original_filename: itemDiv.querySelector('label').title.split(' (')[0],
                status: itemDiv.dataset.statusExplicit,
                file_exists_on_server: itemDiv.dataset.fileExists,
            };
            updateSmiItemActions(itemDiv, smiData, jsData);
        });

        // Pasang event listener untuk semua aksi
        sourceMediaItemsListContainer.addEventListener('click', async function(e) {
            // Dispatch event when a checkbox is clicked
            if (e.target.classList.contains('source-media-checkbox')) {
                // Use a short timeout to allow the 'checked' state to update before firing the event
                setTimeout(() => {
                    document.dispatchEvent(new CustomEvent('sourceSelectionChanged'));
                }, 50);
            }

            const button = e.target.closest('button.btn');
            if (!button) return;
            
            const smiDiv = button.closest('.source-media-item');
            const smiId = smiDiv.dataset.smiId;
            const csrfToken = editorForm.querySelector('input[name="csrf_token"]')?.value || '';
            const filenameForConfirm = smiDiv.querySelector('label')?.title || `ID ${smiId}`;

            if (button.classList.contains('preview-smi-btn')) {
                videoPreviewModalLabelTitle.textContent = `Preview: ${button.dataset.filename}`;
                videoPlayerInModal.src = jsData.previewSourceVideoUrlTemplate.replace('0', smiId);
                bsVideoPreviewModal.show();
                videoPlayerInModal.play().catch(err => console.warn("Autoplay was prevented:", err));
            }

            else if (button.classList.contains('delete-smi-btn')) {
                if (!confirm(`Yakin ingin menghapus file "${filenameForConfirm}"?`)) return;
                button.disabled = true;
                try {
                    const res = await fetch(jsData.deleteSourceVideoUrlTemplate.replace('0', smiId), { 
                        method: 'POST', 
                        headers: { 'X-CSRFToken': csrfToken } 
                    });
                    const result = await res.json();
                    showToast(result.message, result.status);
                    if (res.ok && result.status === 'success') {
                        smiDiv.remove();
                        if (sourceMediaItemsListContainer.children.length === 0) {
                             sourceMediaItemsListContainer.innerHTML = '<p id="no-source-media-message" class="text-muted small p-3 text-center">Belum ada video sumber aktif.</p>';
                        }
                        // Beri tahu bagian lain dari aplikasi bahwa daftar media telah diperbarui
                        document.dispatchEvent(new CustomEvent('sourceMediaUpdated'));
                    }
                } catch (err) { 
                    showToast('Kesalahan jaringan saat menghapus.', 'danger');
                } finally { 
                    button.disabled = false; 
                }
            }

            else if (button.classList.contains('retry-smi-btn')) {
                button.disabled = true;
                button.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
                try {
                    const res = await fetch(jsData.retrySmiUrlTemplate.replace('0', smiId), { 
                        method: 'POST', 
                        headers: { 'X-CSRFToken': csrfToken } 
                    });
                    const result = await res.json();
                    showToast(result.message, result.status);
                    if (res.ok && result.status === 'success') {
                        addOrUpdateSourceMedia(result.smi_updated_data, elements);
                        if (window.taskManager && result.new_task_id) {
                            window.taskManager.startPollingForSingleTask(result.new_task_id);
                        }
                        // Beri tahu bagian lain dari aplikasi bahwa daftar media telah diperbarui
                        document.dispatchEvent(new CustomEvent('sourceMediaUpdated'));
                    }
                } catch (err) { 
                    showToast('Kesalahan jaringan saat mencoba ulang.', 'danger');
                } finally {
                    button.disabled = false;
                    button.innerHTML = '<i class="bi bi-arrow-clockwise"></i>';
                }
            }
        });
    }

    // Panggil sekali saat inisialisasi untuk mengisi dropdown
    populateSplitScreenVideoSelectors();

    if (sourceMediaFilterInputElement) {
        sourceMediaFilterInputElement.addEventListener('input', function() {
            const filterText = this.value.toLowerCase().trim();
            sourceMediaItemsListContainer.querySelectorAll('.source-media-item').forEach(item => {
                const filename = item.dataset.filename || '';
                item.style.display = filename.includes(filterText) ? '' : 'none';
            });
        });
    }

    // Handler untuk tombol refresh
    const refreshButton = document.getElementById('refresh-source-media-btn');
    if (refreshButton) {
        refreshButton.addEventListener('click', async function() {
            refreshButton.disabled = true;
            refreshButton.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Loading...';

            try {
                await refreshSourceMediaList(elements, jsData);
                console.log('Source media list refreshed successfully');
            } catch (error) {
                console.error('Failed to refresh source media list:', error);
            } finally {
                refreshButton.disabled = false;
                refreshButton.innerHTML = '<i class="bi bi-arrow-clockwise"></i> Refresh';
            }
        });
    }

    console.log("[SourceMediaManager] Initialized.");
}

// Fungsi untuk merefresh list source media
export async function refreshSourceMediaList(elements, jsData) {
   const { sourceMediaItemsListContainer, sourceMediaItemHtmlTemplate } = elements;
   const jsDataObj = jsData; // Gunakan jsData yang diteruskan langsung

   if (!sourceMediaItemsListContainer || !sourceMediaItemHtmlTemplate) return;

   try {
       const response = await fetch(jsDataObj.sourceMediaListUrl, {
           method: 'GET',
           headers: {
               'X-CSRFToken': document.querySelector('input[name="csrf_token"]')?.value || ''
           }
       });

       if (!response.ok) {
           throw new Error(`HTTP error! status: ${response.status}`);
       }

       const result = await response.json();

       if (result.success) {
           // Hapus semua item yang ada
           sourceMediaItemsListContainer.innerHTML = '';

           if (result.media_items.length === 0) {
               sourceMediaItemsListContainer.innerHTML = '<p id="no-source-media-message" class="text-muted small p-3 text-center">Belum ada video sumber aktif.</p>';
           } else {
               result.media_items.forEach(smiData => {
                   const itemDiv = sourceMediaItemHtmlTemplate.content.firstElementChild.cloneNode(true);
                   sourceMediaItemsListContainer.appendChild(itemDiv);

                   // Perbarui data sesuai dengan format yang ada
                   itemDiv.dataset.smiId = smiData.id;
                   itemDiv.dataset.filename = (smiData.display_filename || smiData.original_filename).toLowerCase();
                   itemDiv.dataset.statusExplicit = smiData.status;
                   itemDiv.dataset.fileExists = smiData.file_exists_on_server ? 'true' : 'false';

                   const checkbox = itemDiv.querySelector('.source-media-checkbox');
                   checkbox.value = smiData.id;
                   checkbox.id = `smi-check-${smiData.id}`;
                   checkbox.disabled = !(Boolean(smiData.file_exists_on_server)) || ['processing', 'queued'].includes(smiData.status);

                   const label = itemDiv.querySelector('label.form-check-label');
                   label.setAttribute('for', `smi-check-${smiData.id}`);
                   const displayFilename = smiData.display_filename || smiData.original_filename;
                   label.title = `${displayFilename} (${smiData.size_str || 'N/A'}) • Durasi: ${smiData.duration_str || 'N/A'}`;
                   label.innerHTML = `${displayFilename} <small class="text-muted">(${(smiData.size_str || 'N/A')} • ${smiData.duration_str || 'N/A'})</small>`;

                   // Pastikan tombol preview ada dengan memanggil updateSmiItemActions
                   updateSmiItemActions(itemDiv, smiData, jsDataObj);
               });
           }

           // Update dropdown split screen
           populateSplitScreenVideoSelectors();

           // Dispatch event untuk update komponen lain
           document.dispatchEvent(new CustomEvent('sourceMediaUpdated'));

           showToast('Daftar video sumber berhasil diperbarui', 'success');
       } else {
           showToast(result.error || 'Gagal memperbarui daftar video', 'danger');
       }
   } catch (error) {
       console.error('Error refreshing source media list:', error);
       showToast('Kesalahan jaringan saat memperbarui daftar video', 'danger');
   }
}
