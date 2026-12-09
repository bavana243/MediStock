document.addEventListener("DOMContentLoaded", function () {
  var saleForm = document.getElementById("saleForm");
  if (saleForm) {
    saleForm.addEventListener("submit", function () {
      var button = document.getElementById("recordSaleButton");
      if (button) {
        button.disabled = true;
        button.textContent = "Recording...";
      }
    });
  }

  function dashboardChartOptions(showLegend) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          display: showLegend,
          position: "bottom",
          align: "start",
          labels: {
            color: "#65728a",
            usePointStyle: true,
            pointStyle: "circle",
            boxWidth: 8,
            boxHeight: 8,
            padding: 16,
            font: { family: '"Inter", "Segoe UI", Arial, sans-serif', size: 10, weight: "600" }
          }
        },
        tooltip: {
          backgroundColor: "#17233f",
          titleColor: "#ffffff",
          bodyColor: "#dce5f3",
          borderColor: "rgba(255,255,255,.14)",
          borderWidth: 1,
          cornerRadius: 8,
          displayColors: true,
          padding: 10,
          callbacks: {
            label: function (context) {
              var value = typeof context.parsed.y === "number" ? context.parsed.y : context.parsed.x;
              return context.dataset.label + ": " + Number(value || 0).toLocaleString();
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false, drawBorder: false },
          ticks: {
            color: "#7c899f",
            autoSkip: true,
            maxTicksLimit: 8,
            maxRotation: 25,
            minRotation: 0,
            font: { family: '"Inter", "Segoe UI", Arial, sans-serif', size: 9 },
            callback: function (value) {
              var label = String(this.getLabelForValue(value));
              return label.length > 15 ? label.slice(0, 12) + "..." : label;
            }
          }
        },
        y: {
          beginAtZero: true,
          grid: { color: "rgba(126,144,170,.16)", drawBorder: false },
          ticks: {
            color: "#7c899f",
            precision: 0,
            font: { family: '"Inter", "Segoe UI", Arial, sans-serif', size: 9 }
          }
        }
      }
    };
  }

  if (window.stockDistribution && window.stockDistribution.length && document.getElementById("stockChart")) {
    new Chart(document.getElementById("stockChart"), {
      type: "bar",
      data: {
        labels: window.stockDistribution.map(function (item) { return item.name; }),
        datasets: [{
          label: "Available units",
          data: window.stockDistribution.map(function (item) { return item.quantity; }),
          backgroundColor: "rgba(58,111,211,.78)",
          borderColor: "#3a6fd3",
          borderWidth: 1,
          borderRadius: 6,
          borderSkipped: false,
          maxBarThickness: 34
        }]
      },
      options: dashboardChartOptions(true)
    });
  }

  if (window.demandData && window.demandData.length && document.getElementById("demandChart")) {
    new Chart(document.getElementById("demandChart"), {
      type: "bar",
      data: {
        labels: window.demandData.map(function (item) { return item.name; }),
        datasets: [{
          label: "Predicted demand",
          data: window.demandData.map(function (item) { return item.demand_7; }),
          backgroundColor: "rgba(119,96,206,.78)",
          borderColor: "#7760ce",
          borderWidth: 1,
          borderRadius: 6,
          borderSkipped: false,
          maxBarThickness: 34
        }]
      },
      options: dashboardChartOptions(true)
    });
  }

  if (window.salesTrend && window.salesTrend.has_data && document.getElementById("salesTrendChart")) {
    new Chart(document.getElementById("salesTrendChart"), {
      type: "line",
      data: {
        labels: window.salesTrend.labels,
        datasets: [{
          label: "Units sold",
          data: window.salesTrend.quantities,
          borderColor: "#168a83",
          backgroundColor: "rgba(22,138,131,.13)",
          fill: true,
          tension: 0.32,
          borderWidth: 2.5,
          pointRadius: 2,
          pointHoverRadius: 5,
          pointBackgroundColor: "#ffffff",
          pointBorderColor: "#168a83",
          pointBorderWidth: 2
        }]
      },
      options: dashboardChartOptions(true)
    });
  }

  if (window.lowStockData && window.lowStockData.length && document.getElementById("lowStockChart")) {
    new Chart(document.getElementById("lowStockChart"), {
      type: "bar",
      data: {
        labels: window.lowStockData.map(function (item) { return item.name; }),
        datasets: [
          {
            label: "Available units",
            data: window.lowStockData.map(function (item) { return item.stock; }),
            backgroundColor: "rgba(218,101,96,.82)",
            borderColor: "#da6560",
            borderWidth: 1,
            borderRadius: 5,
            borderSkipped: false,
            maxBarThickness: 30
          },
          {
            label: "Reorder level",
            data: window.lowStockData.map(function (item) { return item.reorder_level; }),
            backgroundColor: "rgba(224,164,66,.82)",
            borderColor: "#e0a442",
            borderWidth: 1,
            borderRadius: 5,
            borderSkipped: false,
            maxBarThickness: 30
          }
        ]
      },
      options: dashboardChartOptions(true)
    });
  }
});
