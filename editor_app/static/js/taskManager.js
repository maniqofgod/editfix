// static/js/taskManager.js
import { showToast } from './utils.js';
import { addOrUpdateSourceMedia as addOrUpdateSourceMediaItemInUi } from './sourceMediaManager.js';

const taskPollingIntervals = {};
const ACTIVE_TASKS_STORAGE_KEY = 'activeVideoProcessingTasks';
const COMBINE_JOB_MAP_KEY = 'combineJobSmiMap';
let combineJobSmiMap = {}; // Peta untuk melacak SMI untuk pekerjaan gabungan

function storeCombineJobMap() {
    try {
        localStorage.setItem(COMBINE_JOB_MAP_KEY, JSON.stringify(combineJobSmiMap));
    } catch (e) {
        console.error('[TaskManager] Error storing combine job map:', e);
    }
}

function loadCombineJobMap() {
    try {
        combineJobSmiMap = JSON.parse(localStorage.getItem(COMBINE_JOB_MAP_KEY) || '{}');
    } catch (e) {
        console.error('[TaskManager] Error loading combine job map:', e);
        combineJobSmiMap = {};
    }
}

/**
 * Store active task information in localStorage
 * @param {string} taskId - The task ID
 * @param {string} filename - The filename associated with the task
 * @param {string} state - The current state of the task
 * @param {Object|null} info - The info object from the task status
 */
function storeActiveTask(taskId, filename, state = 'PENDING', info = null) {
    try {
        const storedTasks = JSON.parse(localStorage.getItem(ACTIVE_TASKS_STORAGE_KEY) || '{}');
        storedTasks[taskId] = {
            id: taskId,
            filename: filename,
            state: state,
            lastUpdated: new Date().toISOString(),
            info: info
        };
        localStorage.setItem(ACTIVE_TASKS_STORAGE_KEY, JSON.stringify(storedTasks));
    } catch (e) {
        console.error('[TaskManager] Error storing task in localStorage:', e);
    }
}

/**
 * Remove a task from localStorage when it's completed or failed
 * @param {string} taskId - The task ID to remove
 */
function removeStoredTask(taskId) {
    try {
        const storedTasks = JSON.parse(localStorage.getItem(ACTIVE_TASKS_STORAGE_KEY) || '{}');
        if (storedTasks[taskId]) {
            delete storedTasks[taskId];
            localStorage.setItem(ACTIVE_TASKS_STORAGE_KEY, JSON.stringify(storedTasks));
        }
    } catch (e) {
        console.error('[TaskManager] Error removing task from localStorage:', e);
    }
}

/**
 * Get all active tasks from localStorage
 * @returns {Object} - Object containing active tasks
 */
function getStoredActiveTasks() {
    try {
        return JSON.parse(localStorage.getItem(ACTIVE_TASKS_STORAGE_KEY) || '{}');
    } catch (e) {
        console.error('[TaskManager] Error retrieving tasks from localStorage:', e);
        return {};
    }
}

function createTaskStatusUi(taskId, filename, elements) {
    const { tasksStatusContainer } = elements;
    if (!tasksStatusContainer) return null;
    document.getElementById('no-tasks-message')?.remove();
    const taskDiv = document.createElement('div');
    taskDiv.className = 'list-group-item task-status-item';
    taskDiv.id = `task-${taskId}`;
    taskDiv.dataset.status = 'PENDING';
    taskDiv.innerHTML = `
        <div class="d-flex w-100 justify-content-between">
            <h6 class="mb-1 task-filename text-truncate" title="${filename}">${filename}</h6>
            <small class="text-muted task-id-display">ID: ${taskId.substring(0,8)}...</small>
        </div>
        <div class="d-flex align-items-center mt-1">
            <span class="badge bg-secondary status-badge me-2">PENDING</span>
            <div class="progress flex-grow-1" style="height: 8px;" role="progressbar">
                <div class="progress-bar" style="width: 2%; transition: width 0.5s ease-in-out;"></div>
            </div>
        </div>
        <div class="d-flex justify-content-between align-items-center mt-1">
            <div class="flex-grow-1">
                <small class="task-current-step fw-bold text-primary d-block">Setup</small>
                <small class="task-message text-muted d-block">Menunggu di antrian...</small>
            </div>
            <button class="btn btn-sm btn-outline-danger cancel-task-btn ms-2" data-task-id="${taskId}">
                <i class="bi bi-x-circle"></i> Batalkan
            </button>
        </div>
        <div class="task-result-links mt-2"></div>`;
    tasksStatusContainer.prepend(taskDiv);
    return taskDiv;
}

function updateTaskStatusUi(taskId, taskData, elements) {
    let taskDiv = document.getElementById(`task-${taskId}`);
    if (!taskDiv) {
        const storedTasks = getStoredActiveTasks();
        if (storedTasks[taskId]) {
            taskDiv = createTaskStatusUi(taskId, storedTasks[taskId].filename, elements);
        }
        if (!taskDiv) return;
    }
    const { jsData } = elements;
    taskDiv.dataset.status = taskData.state;
    const statusBadge = taskDiv.querySelector('.status-badge');
    const progressBar = taskDiv.querySelector('.progress-bar');
    const taskMessage = taskDiv.querySelector('.task-message');
    const currentStepDisplay = taskDiv.querySelector('.task-current-step');
    const resultLinks = taskDiv.querySelector('.task-result-links');
    const cancelButton = taskDiv.querySelector('.cancel-task-btn');
    let badgeClass = 'bg-secondary', progress = 0, statusText = taskData.state, messageText = taskData.info?.status || '...', isAnimated = true, currentStepText = taskData.info?.current_step || '...';
    
    switch (taskData.state) {
        case 'SUCCESS':
            badgeClass = 'bg-success'; progress = 100; isAnimated = false; statusText = "Sukses";
            messageText = taskData.info?.result?.message || "Proses berhasil.";
            currentStepText = "Selesai";
            
            const resultData = taskData.info?.result;
            let linksHtml = '';

            if (resultData && ['success', 'partial_success'].includes(resultData.status)) {
                const downloadUrlBase = `/processing/download/processed/`;
                if (['video_penuh', 'bundle', 'full_video_with_transitions', 'hightlight_combined', 'clips_cut_combined', 'merge', 'picture_in_picture'].includes(resultData.type) && (resultData.filename || resultData.output_filename)) {
                    const filename = resultData.filename || resultData.output_filename;
                    linksHtml += `<a href="${downloadUrlBase}${filename.replace(/\\/g, '/')}" class="btn btn-sm btn-outline-primary"><i class="bi bi-download"></i> Unduh</a>`;
                }
                else if (resultData.type in ['clips_cut', 'hightlight'] && resultData.clips) {
                    const clips = resultData.clips;
                    if (clips && clips.length > 0) {
                        linksHtml += `
                            <div class="btn-group mb-1" role="group">
                                <button class="btn btn-sm btn-outline-primary dropdown-toggle" type="button" data-bs-toggle="dropdown" aria-expanded="false">
                                    <i class="bi bi-collection-play"></i> Klip (${clips.length})
                                </button>
                                <ul class="dropdown-menu dropdown-menu-end">`;
                        clips.forEach(clip => {
                            const truncatedName = clip.filename.length > 35 ? clip.filename.substring(0, 32) + '...' : clip.filename;
                            linksHtml += `<li><a class="dropdown-item" href="${downloadUrlBase}${clip.filename.replace(/\\/g, '/')}">${truncatedName}</a></li>`;
                        });
                        linksHtml += `
                                </ul>
                            </div>
                            <a href="/processing/download/all_clips/${taskId}" class="btn btn-sm btn-success w-100"><i class="bi bi-file-zip-fill"></i> Unduh Semua (.zip)</a>
                        `;
                    }
                }
            }

            if (jsData.historyUrl) {
                linksHtml += ` <a href="${jsData.historyUrl}" class="btn btn-sm btn-outline-secondary"><i class="bi bi-folder-check me-1"></i>Riwayat</a>`;
            }

            resultLinks.innerHTML = linksHtml.trim();
            if (cancelButton) cancelButton.style.display = 'none';
            showToast(`Tugas untuk "${taskDiv.querySelector('.task-filename').textContent}" berhasil diselesaikan!`, 'success');
            // Fallthrough to add close button
        case 'FAILURE':
        case 'REVOKED':
            if (taskData.state !== 'SUCCESS') {
                badgeClass = 'bg-danger'; progress = 100; isAnimated = false;
                statusText = taskData.state === 'FAILURE' ? 'Gagal' : 'Dibatalkan';
                messageText = taskData.info?.error || "Terjadi kesalahan.";
                currentStepText = "Gagal";
                if (cancelButton) cancelButton.style.display = 'none';
            }
            
            // Tambahkan tombol tutup untuk semua status akhir
            if (!taskDiv.querySelector('.remove-task-btn')) {
                const removeButton = document.createElement('button');
                removeButton.className = 'btn btn-sm btn-outline-secondary remove-task-btn ms-2';
                removeButton.innerHTML = '<i class="bi bi-x"></i> Tutup';
                removeButton.onclick = function() {
                    taskDiv.remove();
                    removeStoredTask(taskId); // Hapus dari storage saat ditutup
                    if (elements.tasksStatusContainer.children.length === 0) {
                        elements.globalStatusArea.style.display = 'none';
                    }
                };
                if(resultLinks) resultLinks.appendChild(removeButton);
            }
            break;
        case 'PROGRESS':
            badgeClass = 'bg-primary'; progress = taskData.info?.progress || 0;
            messageText = taskData.info?.status || '...';
            break;
        case 'STARTED':
            badgeClass = 'bg-info text-dark'; progress = 2;
            messageText = 'Memulai proses...';
            currentStepText = "Memulai";
            break;
    }
    statusBadge.className = `badge ${badgeClass} status-badge me-2`;
    statusBadge.textContent = statusText;
    progressBar.style.width = `${progress}%`;
    progressBar.className = `progress-bar ${badgeClass}`;
    if(isAnimated) progressBar.classList.add('progress-bar-striped', 'progress-bar-animated');
    taskMessage.textContent = messageText;
    if(currentStepDisplay) currentStepDisplay.textContent = currentStepText;
}

function stopPollingForTask(taskId, elements) {
    clearInterval(taskPollingIntervals[taskId]);
    delete taskPollingIntervals[taskId];
    // Jangan hapus dari storage di sini agar status tetap ada setelah refresh
    // Tombol process selalu diaktifkan kembali, bahkan jika masih ada task yang running
    // agar user bisa mulai task baru sesuai dengan limit akun
    elements.processVideoButton.disabled = false;
    elements.processVideoButton.innerHTML = '<i class="bi bi-rocket-launch-fill me-2"></i> PROSES VIDEO PILIHAN';
}

function startPollingForSingleTask(taskId, elements, filename) {
    if (taskPollingIntervals[taskId]) return;
    
    if (filename) {
        storeActiveTask(taskId, filename);
    }
    const intervalId = setInterval(async () => {
        try {
            const res = await fetch(elements.jsData.statusUrlTemplate.replace('_PLACEHOLDER_', taskId));
            if (!res.ok) {
                if(res.status === 404) {
                    updateTaskStatusUi(taskId, { state: 'FAILURE', info: { error: 'Task tidak ditemukan di server.' }}, elements);
                    stopPollingForTask(taskId, elements);
                }
                return;
            }
            const data = await res.json();
            
            // Selalu perbarui data di localStorage dengan status terbaru
            const currentFilename = getStoredActiveTasks()[taskId]?.filename || 'Processing...';
            storeActiveTask(taskId, data.info?.original_filename || currentFilename, data.state, data.info);

            updateTaskStatusUi(taskId, data, elements);

            if (data.info && data.info.source_media_item_id) {
                 const smiData = {
                    id: data.info.source_media_item_id,
                    status: data.state === 'SUCCESS' ? 'success' : (data.state === 'FAILURE' ? 'failed_processing' : 'processing'),
                    original_filename: data.info.original_filename || 'Loading...',
                    file_exists_on_server: true,
                 }
                 addOrUpdateSourceMediaItemInUi(smiData, elements);
            }
            if (['SUCCESS', 'FAILURE', 'REVOKED'].includes(data.state)) {
                if (data.state === 'SUCCESS') {
                    // Handle combine job cleanup
                    if (combineJobSmiMap[taskId]) {
                        const smiIdsToRemove = combineJobSmiMap[taskId];
                        smiIdsToRemove.forEach(smiId => {
                            const smiElement = document.querySelector(`.source-media-item[data-smi-id="${smiId}"]`);
                            if (smiElement) {
                                smiElement.remove();
                            }
                        });
                        delete combineJobSmiMap[taskId];
                        storeCombineJobMap();
                    }

                    // Handle merge job cleanup
                    const resultData = data.info?.result;
                    if (resultData && (resultData.type === 'merge' || resultData.type === 'picture_in_picture')) {
                        // For merge and picture-in-picture jobs, remove the input videos from UI
                        const settings = data.info?.settings || {};
                        let smiIdsToRemove = [];

                        if (resultData.type === 'merge') {
                            smiIdsToRemove = settings.merge_smi_ids || [];
                        } else if (resultData.type === 'picture_in_picture') {
                            smiIdsToRemove = settings.pip_smi_ids || [];
                        }

                        console.log(`[TaskManager] ${resultData.type} job cleanup - SMI IDs to remove:`, smiIdsToRemove);
                        smiIdsToRemove.forEach(smiId => {
                            const smiElement = document.querySelector(`.source-media-item[data-smi-id="${smiId}"]`);
                            console.log(`[TaskManager] Removing SMI element for ${resultData.type}:`, smiId, smiElement);
                            if (smiElement) {
                                smiElement.remove();
                            }
                        });
                    }
                }
                stopPollingForTask(taskId, elements);
            }
        } catch (e) {
            console.error(`Polling error for ${taskId}:`, e);
            stopPollingForTask(taskId, elements);
        }
    }, 2000);
    taskPollingIntervals[taskId] = intervalId;
}

export function initializeTaskManager(elements, jsData) {
    const { processVideoButton, editorForm, tasksStatusContainer, globalStatusArea } = elements;
    
    loadCombineJobMap();

    // Fungsi untuk memperbarui visibilitas tombol "Bersihkan"
    function updateClearButtonVisibility() {
        const clearBtn = document.getElementById('clear-finished-tasks-btn');
        if (!clearBtn) return;
        const finishedTasks = document.querySelectorAll('.task-status-item[data-status="SUCCESS"], .task-status-item[data-status="FAILURE"], .task-status-item[data-status="REVOKED"]');
        clearBtn.style.display = finishedTasks.length > 0 ? 'inline-block' : 'none';
    }

    // Tambahkan tombol "Bersihkan Selesai" ke header area status
    if (globalStatusArea) {
        const header = globalStatusArea.querySelector('.card-header');
        if (header && !document.getElementById('clear-finished-tasks-btn')) {
            const clearBtn = document.createElement('button');
            clearBtn.id = 'clear-finished-tasks-btn';
            clearBtn.className = 'btn btn-sm btn-outline-warning float-end';
            clearBtn.innerHTML = '<i class="bi bi-check2-all me-1"></i> Bersihkan';
            clearBtn.title = 'Bersihkan semua tugas yang sudah selesai';
            clearBtn.style.display = 'none';
            clearBtn.onclick = () => {
                document.querySelectorAll('.task-status-item').forEach(taskItem => {
                    const status = taskItem.dataset.status;
                    if (['SUCCESS', 'FAILURE', 'REVOKED'].includes(status)) {
                        const taskId = taskItem.id.replace('task-', '');
                        removeStoredTask(taskId);
                        taskItem.remove();
                    }
                });
                if (tasksStatusContainer.children.length === 0) {
                    globalStatusArea.style.display = 'none';
                }
                updateClearButtonVisibility();
            };
            header.appendChild(clearBtn);
        }
    }

    // Fungsi untuk tombol "Tutup Semua Selesai" di sebelah Status Pemrosesan
    function addClearCompletedTasksButton() {
        const clearCompletedBtn = document.getElementById('clear-completed-tasks-btn');
        if (!clearCompletedBtn) return;

        clearCompletedBtn.addEventListener('click', () => {
            const finishedTasks = document.querySelectorAll('.task-status-item[data-status="SUCCESS"], .task-status-item[data-status="FAILURE"], .task-status-item[data-status="REVOKED"]');
            if (finishedTasks.length === 0) {
                showToast('Tidak ada tugas yang sudah selesai untuk ditutup.', 'info');
                return;
            }

            if (!confirm('Apakah Anda yakin ingin menutup semua status tugas yang sudah selesai?')) {
                return;
            }

            finishedTasks.forEach(taskItem => {
                const taskId = taskItem.id.replace('task-', '');
                removeStoredTask(taskId);
                taskItem.remove();
            });

            if (tasksStatusContainer.children.length === 0) {
                globalStatusArea.style.display = 'none';
            }

            showToast('Semua status tugas selesai telah ditutup.', 'success');
            updateClearButtonVisibility();
        });
    }

    // Panggil fungsi untuk menambahkan event listener
    addClearCompletedTasksButton();

    function restoreActiveTasks() {
        const storedTasks = getStoredActiveTasks();
        const now = new Date();

        // Hapus tugas yang sangat lama (lebih dari 24 jam)
        Object.keys(storedTasks).forEach(taskId => {
            const taskInfo = storedTasks[taskId];
            if (taskInfo.lastUpdated) {
                const lastUpdated = new Date(taskInfo.lastUpdated);
                const hoursSinceUpdate = (now - lastUpdated) / (1000 * 60 * 60);
                if (hoursSinceUpdate > 24) {
                    removeStoredTask(taskId);
                    delete storedTasks[taskId];
                }
            }
        });

        const taskIdsToRestore = Object.keys(storedTasks);

        if (taskIdsToRestore.length > 0) {
            globalStatusArea.style.display = 'block';
            document.getElementById('no-tasks-message')?.remove();

            taskIdsToRestore.forEach(taskId => {
                const taskInfo = storedTasks[taskId];
                createTaskStatusUi(taskId, taskInfo.filename, elements);
                // Perbarui UI dengan data yang tersimpan, termasuk hasil akhir
                updateTaskStatusUi(taskId, { state: taskInfo.state, info: taskInfo.info }, elements);

                // Hanya mulai polling untuk tugas yang belum selesai
                if (!['SUCCESS', 'FAILURE', 'REVOKED'].includes(taskInfo.state)) {
                    startPollingForSingleTask(taskId, elements, taskInfo.filename);
                }
            });
        } else {
            globalStatusArea.style.display = 'none';
        }
        updateClearButtonVisibility();
    }
    
    setTimeout(restoreActiveTasks, 500);
    
    if (processVideoButton) {
        processVideoButton.addEventListener('click', async function() {
            const outputMode = editorForm.querySelector('[name="ai_output_mode"]').value;
            const selectedCheckboxes = editorForm.querySelectorAll('.source-media-checkbox:checked');

            // Validasi berdasarkan Mode Output
            if (outputMode === 'split_screen_overlay') {
                const leftVideo = editorForm.querySelector('[name="split_video_left"]').value;
                const rightVideo = editorForm.querySelector('[name="split_video_right"]').value;
                const overlayImageId = editorForm.querySelector('[name="overlay_image_id"]').value;
                const overlayImageFile = editorForm.querySelector('[name="overlay_image_file"]').files[0];

                if (!leftVideo || !rightVideo) {
                    showToast('Untuk mode Split Screen, pilih tepat dua video dari daftar sumber dan atur posisinya.', 'warning');
                    return;
                }
                if (!overlayImageId && !overlayImageFile) {
                    showToast('Untuk mode Split Screen, pilih atau unggah gambar untuk overlay.', 'warning');
                    return;
                }
            } else if (outputMode === 'bundle') {
                if (selectedCheckboxes.length < 2) {
                    showToast('Untuk mode Gabungkan Video, pilih setidaknya dua video sumber.', 'warning');
                    return;
                }
            } else if (outputMode === 'picture_in_picture') {
                if (selectedCheckboxes.length !== 2) {
                    showToast('Untuk mode Picture-in-Picture, pilih tepat dua video sumber untuk digabungkan.', 'warning');
                    return;
                }
            } else if (outputMode === 'merge') {
                if (selectedCheckboxes.length === 0) {
                    showToast('Pilih setidaknya satu video sumber untuk merge.', 'warning');
                    return;
                }
            } else { // For 'video_penuh', 'hightlight', 'clips_cut'
                if (selectedCheckboxes.length === 0) {
                    showToast('Pilih setidaknya satu video sumber untuk diproses.', 'warning');
                    return;
                }
            }

            this.disabled = true;
            this.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Memulai Proses...';
            globalStatusArea.style.display = 'block';
            tasksStatusContainer.innerHTML = '<p id="no-tasks-message" class="text-center text-muted">Mengirim pekerjaan ke server...</p>';
            try {
                const formData = new FormData(editorForm);
                const response = await fetch(jsData.processUrl, { 
                    method: 'POST', body: formData,
                    headers: {'X-CSRFToken': editorForm.querySelector('input[name="csrf_token"]')?.value || ''}
                });
                const result = await response.json();
                
                if (response.ok && result.status === 'started' && result.task_ids) {
                    showToast(result.message || `Proses dimulai untuk ${result.total_videos_queued} video.`, 'info');
                    tasksStatusContainer.innerHTML = '';
                    result.processed_smi_info.forEach(smiInfo => {
                        addOrUpdateSourceMediaItemInUi(smiInfo, elements);
                    });
                    const outputMode = editorForm.querySelector('[name="ai_output_mode"]').value;
                    const isCombineJob = outputMode === 'bundle';
                    const isSplitScreenJob = outputMode === 'split_screen_overlay';

                    if ((isCombineJob || isSplitScreenJob) && result.task_ids.length === 1) {
                        const taskId = result.task_ids[0];
                        let filename = `Tugas Gabungan`;
                        if (isSplitScreenJob) {
                            filename = 'Split Screen + Overlay';
                        } else { // isCombineJob
                            filename = `Gabungan dari ${result.processed_smi_info.length} video`;
                            combineJobSmiMap[taskId] = result.processed_smi_info.map(smi => smi.id);
                            storeCombineJobMap();
                        }
                        createTaskStatusUi(taskId, filename, elements);
                        startPollingForSingleTask(taskId, elements, filename);
                    } else {
                        result.task_ids.forEach(taskId => {
                            const smiInfo = result.processed_smi_info.find(s => s.task_id === taskId);
                            const filename = smiInfo ? smiInfo.original_filename : `Task ${taskId.substring(0,8)}`;
                            createTaskStatusUi(taskId, filename, elements);
                            startPollingForSingleTask(taskId, elements, filename);
                        });
                    }
                    // Aktifkan kembali tombol setelah memulai proses, untuk memungkinkan multiple processes
                    this.disabled = false;
                    this.innerHTML = '<i class="bi bi-rocket-launch-fill me-2"></i> PROSES VIDEO PILIHAN';
                } else {
                    showToast(result.message || 'Gagal memulai proses di server.', 'danger');
                    this.disabled = false;
                    this.innerHTML = '<i class="bi bi-rocket-launch-fill me-2"></i> PROSES VIDEO PILIHAN';
                }
            } catch (e) {
                showToast('Kesalahan jaringan saat memulai proses.', 'danger');
                this.disabled = false;
                this.innerHTML = '<i class="bi bi-rocket-launch-fill me-2"></i> PROSES VIDEO PILIHAN';
                console.error("Process start error:", e);
            }
        });
    }

    const historyTableBody = document.querySelector('.job-row-item')?.closest('tbody');
    if (historyTableBody) {
        historyTableBody.addEventListener('click', async (e) => {
            const button = e.target.closest('button.delete-job-btn');
            if (!button) return;

            const taskId = button.dataset.taskId;
            const filename = button.dataset.filename;

            if (!confirm(`Anda yakin ingin menghapus riwayat untuk "${filename}"? File hasil yang terkait juga akan dihapus.`)) {
                return;
            }

            button.disabled = true;
            button.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';

            try {
                const deleteUrl = jsData.deleteJobUrlTemplate ? 
                                  jsData.deleteJobUrlTemplate.replace('_PLACEHOLDER_', taskId) :
                                  `/job/delete/${taskId}`;

                const response = await fetch(deleteUrl, {
                    method: 'POST',
                    headers: {'X-CSRFToken': document.querySelector('input[name="csrf_token"]')?.value || ''}
                });
                const result = await response.json();
                showToast(result.message, result.status);
                if (response.ok && result.status === 'success') {
                    button.closest('tr').remove();
                }
            } catch(err) {
                showToast('Gagal menghapus pekerjaan: Kesalahan jaringan.', 'danger');
            } finally {
                button.disabled = false;
                button.innerHTML = '<i class="bi bi-trash3-fill"></i>';
            }
        });
    }
    
    if (tasksStatusContainer) {
        tasksStatusContainer.addEventListener('click', async (e) => {
            const removeButton = e.target.closest('.remove-task-btn');
            if (removeButton) {
                const taskItem = removeButton.closest('.task-status-item');
                if (taskItem) {
                    taskItem.remove();
                    if (tasksStatusContainer.children.length === 0) {
                        globalStatusArea.style.display = 'none';
                    }
                }
                return;
            }
            
            const cancelButton = e.target.closest('.cancel-task-btn');
            if (!cancelButton) return;
            
            const taskId = cancelButton.dataset.taskId;
            if (!taskId) return;
            
            if (!confirm('Anda yakin ingin membatalkan tugas ini?')) {
                return;
            }
            
            cancelButton.disabled = true;
            cancelButton.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
            
            try {
                const cancelUrl = jsData.cancelTaskUrlTemplate ?
                                 jsData.cancelTaskUrlTemplate.replace('_PLACEHOLDER_', taskId) :
                                 `/cancel/${taskId}`;
                
                const response = await fetch(cancelUrl, {
                    method: 'POST',
                    headers: {'X-CSRFToken': document.querySelector('input[name="csrf_token"]')?.value || ''}
                });
                
                const result = await response.json();
                
                if (response.ok && result.status === 'success') {
                    showToast(result.message || 'Tugas berhasil dibatalkan.', 'success');
                    updateTaskStatusUi(taskId, {
                        state: 'REVOKED',
                        info: { error: 'Tugas dibatalkan oleh pengguna.' }
                    }, elements);
                    
                    stopPollingForTask(taskId, elements);
                } else {
                    showToast(result.message || 'Gagal membatalkan tugas.', 'danger');
                    cancelButton.disabled = false;
                    cancelButton.innerHTML = '<i class="bi bi-x-circle"></i> Batalkan';
                }
            } catch (err) {
                console.error('Error cancelling task:', err);
                showToast('Gagal membatalkan tugas: Kesalahan jaringan.', 'danger');
                cancelButton.disabled = false;
                cancelButton.innerHTML = '<i class="bi bi-x-circle"></i> Batalkan';
            }
        });
    }
    
    window.taskManager = {
        startPollingForSingleTask: (taskId, filename = "Retrying task...") => {
            const taskDiv = document.getElementById(`task-${taskId}`);
            if(!taskDiv) createTaskStatusUi(taskId, filename, elements);
            startPollingForSingleTask(taskId, elements, filename);
        },
        
        hasActiveTasks: () => {
            return Object.keys(taskPollingIntervals).length > 0;
        },
        
        getActiveTaskIds: () => {
            return Object.keys(taskPollingIntervals);
        }
    };

    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
            const storedTasks = getStoredActiveTasks();
            const activeTaskIds = Object.keys(taskPollingIntervals);
            
            Object.entries(storedTasks).forEach(([taskId, taskInfo]) => {
                if (!activeTaskIds.includes(taskId) && !['SUCCESS', 'FAILURE', 'REVOKED'].includes(taskInfo.state)) {
                    console.log(`Resuming polling for task ${taskId} on visibility change.`);
                    window.taskManager.startPollingForSingleTask(taskId, taskInfo.filename);
                }
            });
        }
    });

    // Panggil secara berkala untuk memastikan UI tetap sinkron
    setInterval(updateClearButtonVisibility, 3000);

    console.log("[TaskManager] Initialized.");
}
