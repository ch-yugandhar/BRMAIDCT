// JavaScript for result.html
document.addEventListener('DOMContentLoaded', function() {
    // Smooth scrolling for navigation links
    const anchors = document.querySelectorAll('a[href^="#"]');
    
    anchors.forEach(anchor => {
        anchor.addEventListener('click', function (e) {
            e.preventDefault();
            const target = document.querySelector(this.getAttribute('href'));
            if (target) {
                target.scrollIntoView({
                    behavior: 'smooth',
                    block: 'start'
                });
            }
        });
    });

    // Fade in animations for sections
    const observerOptions = {
        threshold: 0.1,
        rootMargin: '0px 0px -50px 0px'
    };

    const observer = new IntersectionObserver(function(entries) {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('visible');
            }
        });
    }, observerOptions);

    // Observe all fade-in elements
    document.querySelectorAll('.fade-in-up').forEach(el => {
        observer.observe(el);
    });

    // Interactive chart functionality
    initializeChart();

    // Button hover effects
    const buttons = document.querySelectorAll('.btn');
    buttons.forEach(button => {
        button.addEventListener('mouseenter', function() {
            this.style.transform = 'translateY(-2px)';
        });
        
        button.addEventListener('mouseleave', function() {
            this.style.transform = 'translateY(0)';
        });
    });

    // Card hover effects
    const cards = document.querySelectorAll('.hover-lift');
    cards.forEach(card => {
        card.addEventListener('mouseenter', function() {
            this.style.transform = 'translateY(-5px)';
            this.style.boxShadow = '0 12px 35px rgba(0,0,0,0.15)';
        });
        
        card.addEventListener('mouseleave', function() {
            this.style.transform = 'translateY(0)';
            this.style.boxShadow = '0 8px 25px rgba(0,0,0,0.1)';
        });
    });

    // Initialize improvement summary
    initializeImprovementSummary();
});

function initializeChart() {
    const chartCanvas = document.getElementById('metricsChart');
    if (!chartCanvas) return;

    const ctx = chartCanvas.getContext('2d');
    
    // Sample data - replace with actual data from backend
    const data = {
        before: {
            biasRate: 0.56,
            bertScore: 0.841,
            empathy: 0.827
        },
        after: {
            biasRate: 0.00,
            bertScore: 0.843,
            empathy: 0.916
        }
    };

    let currentChart = null;
    let currentChartType = 'bar';

    // Chart configurations
    const chartConfigs = {
        bar: {
            type: 'bar',
            data: {
                labels: ['Bias Rate', 'BERTScore', 'Empathy'],
                datasets: [
                    {
                        label: 'Before Mitigation',
                        data: [data.before.biasRate, data.before.bertScore, data.before.empathy],
                        backgroundColor: 'rgba(229, 115, 115, 0.7)',
                        borderColor: 'rgba(229, 115, 115, 1)',
                        borderWidth: 2
                    },
                    {
                        label: 'After Mitigation',
                        data: [data.after.biasRate, data.after.bertScore, data.after.empathy],
                        backgroundColor: 'rgba(76, 175, 80, 0.7)',
                        borderColor: 'rgba(76, 175, 80, 1)',
                        borderWidth: 2
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        beginAtZero: true,
                        max: 1
                    }
                }
            }
        },
        line: {
            type: 'line',
            data: {
                labels: ['Bias Rate', 'BERTScore', 'Empathy'],
                datasets: [
                    {
                        label: 'Before Mitigation',
                        data: [data.before.biasRate, data.before.bertScore, data.before.empathy],
                        borderColor: 'rgba(229, 115, 115, 1)',
                        backgroundColor: 'rgba(229, 115, 115, 0.1)',
                        tension: 0.4
                    },
                    {
                        label: 'After Mitigation',
                        data: [data.after.biasRate, data.after.bertScore, data.after.empathy],
                        borderColor: 'rgba(76, 175, 80, 1)',
                        backgroundColor: 'rgba(76, 175, 80, 0.1)',
                        tension: 0.4
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        beginAtZero: true,
                        max: 1
                    }
                }
            }
        },
        radar: {
            type: 'radar',
            data: {
                labels: ['Bias Rate', 'BERTScore', 'Empathy'],
                datasets: [
                    {
                        label: 'Before Mitigation',
                        data: [data.before.biasRate, data.before.bertScore, data.before.empathy],
                        borderColor: 'rgba(229, 115, 115, 1)',
                        backgroundColor: 'rgba(229, 115, 115, 0.2)',
                        pointBackgroundColor: 'rgba(229, 115, 115, 1)'
                    },
                    {
                        label: 'After Mitigation',
                        data: [data.after.biasRate, data.after.bertScore, data.after.empathy],
                        borderColor: 'rgba(76, 175, 80, 1)',
                        backgroundColor: 'rgba(76, 175, 80, 0.2)',
                        pointBackgroundColor: 'rgba(76, 175, 80, 1)'
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    r: {
                        beginAtZero: true,
                        max: 1
                    }
                }
            }
        }
    };

    // Function to update chart
    function updateChart(type) {
        if (currentChart) {
            currentChart.destroy();
        }
        currentChart = new Chart(ctx, chartConfigs[type]);
        currentChartType = type;
    }

    // Initial chart
    updateChart('bar');

    // Button event listeners
    const chartButtons = document.querySelectorAll('.chart-controls button');
    chartButtons.forEach(button => {
        button.addEventListener('click', function() {
            const chartType = this.getAttribute('data-chart');
            updateChart(chartType);
            
            // Update active state
            chartButtons.forEach(btn => btn.classList.remove('active'));
            this.classList.add('active');
        });
    });
}

function initializeImprovementSummary() {
    const summaryContainer = document.getElementById('improvementSummary');
    if (!summaryContainer) return;

    // Sample data - replace with actual data from backend
    const biasReduction = 100;
    const bertImprovement = 0.2;
    const empathyImprovement = 10.7;

    summaryContainer.innerHTML = `
        <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin-bottom: 1rem;">
            <div style="text-align: center;">
                <div style="font-size: 2.5rem; font-weight: 800; color: var(--accent-color); margin-bottom: 0.5rem;">
                    ${biasReduction}%
                </div>
                <div style="color: var(--text-secondary); font-weight: 500;">Bias Rate Reduction</div>
                <div style="color: var(--text-secondary); font-size: 0.9rem; margin-top: 0.5rem;">
                    Complete elimination of bias
                </div>
            </div>
            <div style="text-align: center;">
                <div style="font-size: 2.5rem; font-weight: 800; color: var(--accent-secondary); margin-bottom: 0.5rem;">
                    +${bertImprovement}%
                </div>
                <div style="color: var(--text-secondary); font-weight: 500;">BERTScore Improvement</div>
                <div style="color: var(--text-secondary); font-size: 0.9rem; margin-top: 0.5rem;">
                    Enhanced semantic similarity
                </div>
            </div>
            <div style="text-align: center;">
                <div style="font-size: 2.5rem; font-weight: 800; color: var(--accent-tertiary); margin-bottom: 0.5rem;">
                    +${empathyImprovement}%
                </div>
                <div style="color: var(--text-secondary); font-weight: 500;">Empathy Score Increase</div>
                <div style="color: var(--text-secondary); font-size: 0.9rem; margin-top: 0.5rem;">
                    Better emotional understanding
                </div>
            </div>
        </div>
        <div style="background: linear-gradient(135deg, rgba(76, 175, 80, 0.1), rgba(229, 115, 115, 0.1)); padding: 1.5rem; border-radius: 12px; margin-top: 1rem;">
            <p style="margin: 0; color: var(--text-primary); font-weight: 500;">
                <i class="fa-solid fa-check-circle" style="color: #4caf50; margin-right: 0.5rem;"></i>
                <strong>Overall Success:</strong> Bias mitigation successfully eliminated bias while improving model quality and empathy scores.
            </p>
        </div>
    `;
}
