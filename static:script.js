let selectedDoctorId = null;
let selectedDoctorName = null;
let selectedSlotId = null;
let selectedSlotText = null;

const symptomInput = document.getElementById("symptomInput");
const analyzeBtn = document.getElementById("analyzeBtn");
const resetBtn = document.getElementById("resetBtn");

const loadingBox = document.getElementById("loadingBox");

const resultSection = document.getElementById("resultSection");
const specialtyText = document.getElementById("specialtyText");
const warningBox = document.getElementById("warningBox");
const warningText = document.getElementById("warningText");
const symptomPreview = document.getElementById("symptomPreview");

const doctorSection = document.getElementById("doctorSection");
const doctorList = document.getElementById("doctorList");

const slotSection = document.getElementById("slotSection");
const slotList = document.getElementById("slotList");

const bookingSection = document.getElementById("bookingSection");
const patientName = document.getElementById("patientName");
const patientPhone = document.getElementById("patientPhone");
const selectedDoctorText = document.getElementById("selectedDoctorText");
const selectedSlotTextEl = document.getElementById("selectedSlotText");
const bookBtn = document.getElementById("bookBtn");
const bookingResult = document.getElementById("bookingResult");

function resetSections() {
  resultSection.classList.add("hidden");
  doctorSection.classList.add("hidden");
  slotSection.classList.add("hidden");
  bookingSection.classList.add("hidden");

  doctorList.innerHTML = "";
  slotList.innerHTML = "";
  bookingResult.textContent = "";

  specialtyText.textContent = "-";
  warningText.textContent = "";
  symptomPreview.textContent = "-";

  warningBox.classList.add("hidden");

  selectedDoctorId = null;
  selectedDoctorName = null;
  selectedSlotId = null;
  selectedSlotText = null;

  selectedDoctorText.textContent = "-";
  selectedSlotTextEl.textContent = "-";
}

resetBtn.addEventListener("click", () => {
  symptomInput.value = "";
  patientName.value = "";
  patientPhone.value = "";
  resetSections();
});

analyzeBtn.addEventListener("click", async () => {
  const symptom = symptomInput.value.trim();

  if (!symptom) {
    alert("Vui lòng nhập mô tả triệu chứng.");
    return;
  }

  resetSections();
  loadingBox.classList.remove("hidden");

  try {
    const response = await fetch("/predict", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ symptom })
    });

    const data = await response.json();
    loadingBox.classList.add("hidden");

    if (!response.ok) {
      alert(data.detail || "Có lỗi xảy ra khi phân tích triệu chứng.");
      return;
    }

    resultSection.classList.remove("hidden");
    specialtyText.textContent = data.predicted_specialty || "N/A";
    symptomPreview.textContent = data.symptom || symptom;

    if (data.warning) {
      warningBox.classList.remove("hidden");
      warningText.textContent = data.warning;
    }

    doctorSection.classList.remove("hidden");
    const doctors = data.recommended_doctors || [];

    if (doctors.length === 0) {
      doctorList.innerHTML = `
        <div class="doctor-card">
          <h3>Chưa có dữ liệu bác sĩ</h3>
          <p>Hệ thống chưa lấy được danh sách bác sĩ hoặc cơ sở dữ liệu chưa kết nối.</p>
        </div>
      `;
      return;
    }

    doctors.forEach((doctor) => {
      const div = document.createElement("div");
      div.className = "doctor-card";
      div.innerHTML = `
        <h3>${doctor.doctor_name}</h3>
        <p><strong>Chuyên khoa:</strong> ${doctor.department || data.predicted_specialty}</p>
        <p><strong>Số điện thoại:</strong> ${doctor.phone || "N/A"}</p>
        <p><strong>Email:</strong> ${doctor.email || "N/A"}</p>
        <button type="button">Xem lịch trống</button>
      `;

      const button = div.querySelector("button");
      button.addEventListener("click", () => loadSlots(doctor.doctor_id, doctor.doctor_name));

      doctorList.appendChild(div);
    });
  } catch (error) {
    loadingBox.classList.add("hidden");
    alert("Không thể kết nối tới hệ thống.");
    console.error(error);
  }
});

async function loadSlots(doctorId, doctorName) {
  selectedDoctorId = doctorId;
  selectedDoctorName = doctorName;
  selectedSlotId = null;
  selectedSlotText = null;

  bookingSection.classList.add("hidden");
  bookingResult.textContent = "";
  selectedDoctorText.textContent = doctorName;
  selectedSlotTextEl.textContent = "-";

  try {
    const response = await fetch(`/slots/${doctorId}`);
    const data = await response.json();

    slotSection.classList.remove("hidden");
    slotList.innerHTML = "";

    const slots = data.slots || [];

    if (slots.length === 0) {
      slotList.innerHTML = `
        <div class="slot-card">
          <h3>Không có lịch trống</h3>
          <p>Hiện chưa có khung giờ khả dụng cho bác sĩ này.</p>
        </div>
      `;
      return;
    }

    slots.forEach((slot) => {
      const div = document.createElement("div");
      div.className = "slot-card";
      div.innerHTML = `
        <h3>Khung giờ khám</h3>
        <p><strong>Bắt đầu:</strong> ${slot.slot_start}</p>
        <p><strong>Kết thúc:</strong> ${slot.slot_end}</p>
        <button type="button">Chọn khung giờ này</button>
      `;

      const button = div.querySelector("button");
      button.addEventListener("click", () => selectSlot(slot.slot_id, `${slot.slot_start} → ${slot.slot_end}`));

      slotList.appendChild(div);
    });
  } catch (error) {
    alert("Không thể tải lịch khám.");
    console.error(error);
  }
}

function selectSlot(slotId, slotText) {
  selectedSlotId = slotId;
  selectedSlotText = slotText;

  selectedDoctorText.textContent = selectedDoctorName || "-";
  selectedSlotTextEl.textContent = slotText;

  bookingSection.classList.remove("hidden");
  bookingResult.textContent = "";
}

bookBtn.addEventListener("click", async () => {
  const name = patientName.value.trim();
  const phone = patientPhone.value.trim();

  if (!name || !phone) {
    alert("Vui lòng nhập đầy đủ họ tên và số điện thoại.");
    return;
  }

  if (!selectedDoctorId || !selectedSlotId) {
    alert("Vui lòng chọn bác sĩ và khung giờ trước.");
    return;
  }

  try {
    const response = await fetch("/book-appointment", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        patient_name: name,
        patient_phone: phone,
        doctor_id: selectedDoctorId,
        slot_id: selectedSlotId
      })
    });

    const data = await response.json();

    if (!response.ok) {
      bookingResult.textContent = data.detail || "Đặt lịch thất bại.";
      return;
    }

    bookingResult.textContent = `Đặt lịch thành công. Mã lịch hẹn: ${data.appointment_id}`;
  } catch (error) {
    bookingResult.textContent = "Không thể kết nối tới hệ thống để đặt lịch.";
    console.error(error);
  }
});