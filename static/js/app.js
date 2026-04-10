document.addEventListener("DOMContentLoaded", () => {
    initializeHourlySalesChart();
    initializeCategoryChart();
});

function initializeHourlySalesChart() {
    const canvas = document.getElementById("hourlySalesChart");
    if (!canvas || typeof Chart === "undefined") {
        return;
    }

    const labels = JSON.parse(canvas.dataset.labels || "[]");
    const revenue = JSON.parse(canvas.dataset.revenue || "[]");
    const transactions = JSON.parse(canvas.dataset.transactions || "[]");

    new Chart(canvas, {
        type: "bar",
        data: {
            labels,
            datasets: [
                {
                    label: "Revenue",
                    data: revenue,
                    backgroundColor: "rgba(13, 139, 139, 0.75)",
                    borderRadius: 8,
                    yAxisID: "y",
                },
                {
                    label: "Transactions",
                    data: transactions,
                    type: "line",
                    borderColor: "rgba(242, 169, 59, 1)",
                    backgroundColor: "rgba(242, 169, 59, 0.25)",
                    tension: 0.35,
                    borderWidth: 2,
                    yAxisID: "y1",
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: "top",
                },
            },
            scales: {
                y: {
                    beginAtZero: true,
                    grid: {
                        color: "rgba(24, 35, 47, 0.08)",
                    },
                },
                y1: {
                    beginAtZero: true,
                    position: "right",
                    grid: {
                        drawOnChartArea: false,
                    },
                },
                x: {
                    grid: {
                        display: false,
                    },
                },
            },
        },
    });
}

function initializeCategoryChart() {
    const canvas = document.getElementById("categoryChart");
    if (!canvas || typeof Chart === "undefined") {
        return;
    }

    const labels = JSON.parse(canvas.dataset.labels || "[]");
    const values = JSON.parse(canvas.dataset.values || "[]");

    new Chart(canvas, {
        type: "doughnut",
        data: {
            labels,
            datasets: [
                {
                    data: values,
                    backgroundColor: [
                        "#0d8b8b",
                        "#f2a93b",
                        "#1d3557",
                        "#62b6cb",
                        "#84a98c",
                        "#e07a5f",
                    ],
                    borderWidth: 0,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: "bottom",
                },
            },
            cutout: "64%",
        },
    });
}
