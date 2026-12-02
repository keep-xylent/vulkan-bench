#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <time.h>

static double now_ms() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

static uint32_t* read_spv(const char* path, size_t* size) {
    FILE* f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    *size = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint32_t* buf = malloc(*size);
    fread(buf, 1, *size, f);
    fclose(f);
    return buf;
}

int main(int argc, char** argv) {
    if (argc < 3) return 1;

    void* lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!lib) { fprintf(stderr, "DLOPEN_FAIL: %s\n", dlerror()); return 2; }

    PFN_vkGetInstanceProcAddr getInstProc = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vk_icdGetInstanceProcAddr");
    if (!getInstProc) getInstProc = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vkGetInstanceProcAddr");
    if (!getInstProc) { fprintf(stderr, "NO_PROC_ADDR\n"); return 3; }

    PFN_vkCreateInstance vkCreateInstance = (PFN_vkCreateInstance)getInstProc(NULL, "vkCreateInstance");
    if (!vkCreateInstance) return 4;

    VkApplicationInfo appInfo = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_1 };
    VkInstanceCreateInfo instInfo = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &appInfo };
    VkInstance instance;
    if (vkCreateInstance(&instInfo, NULL, &instance) != VK_SUCCESS) { fprintf(stderr, "INST_FAIL\n"); return 5; }

    #define LOAD_INST(fn) PFN_##fn fn = (PFN_##fn)getInstProc(instance, #fn)
    LOAD_INST(vkEnumeratePhysicalDevices);
    LOAD_INST(vkGetPhysicalDeviceProperties);
    LOAD_INST(vkEnumerateDeviceExtensionProperties);
    LOAD_INST(vkGetPhysicalDeviceQueueFamilyProperties);
    LOAD_INST(vkGetPhysicalDeviceMemoryProperties);
    LOAD_INST(vkCreateDevice);
    LOAD_INST(vkGetDeviceProcAddr);

    uint32_t devCount = 0;
    vkEnumeratePhysicalDevices(instance, &devCount, NULL);
    if (devCount == 0) { fprintf(stderr, "NO_GPU\n"); return 6; }
    VkPhysicalDevice physDev;
    devCount = 1;
    vkEnumeratePhysicalDevices(instance, &devCount, &physDev);

    VkPhysicalDeviceProperties props;
    vkGetPhysicalDeviceProperties(physDev, &props);

    uint32_t extCount = 0;
    vkEnumerateDeviceExtensionProperties(physDev, NULL, &extCount, NULL);

    uint32_t qCount = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(physDev, &qCount, NULL);
    VkQueueFamilyProperties* qProps = malloc(sizeof(VkQueueFamilyProperties) * qCount);
    vkGetPhysicalDeviceQueueFamilyProperties(physDev, &qCount, qProps);
    uint32_t qIdx = 0;
    for (uint32_t i = 0; i < qCount; i++) {
        if (qProps[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { qIdx = i; break; }
    }

    float qPrio = 1.0f;
    VkDeviceQueueCreateInfo qInfo = { .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueFamilyIndex = qIdx, .queueCount = 1, .pQueuePriorities = &qPrio };
    VkDeviceCreateInfo devInfo = { .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &qInfo };
    VkDevice device;
    if (vkCreateDevice(physDev, &devInfo, NULL, &device) != VK_SUCCESS) { fprintf(stderr, "DEV_FAIL\n"); return 7; }

    #define LOAD_DEV(fn) PFN_##fn fn = (PFN_##fn)vkGetDeviceProcAddr(device, #fn)
    LOAD_DEV(vkGetDeviceQueue);
    LOAD_DEV(vkCreateShaderModule);
    LOAD_DEV(vkCreateDescriptorSetLayout);
    LOAD_DEV(vkCreatePipelineLayout);
    LOAD_DEV(vkCreateComputePipelines);
    LOAD_DEV(vkCreateBuffer);
    LOAD_DEV(vkGetBufferMemoryRequirements);
    LOAD_DEV(vkAllocateMemory);
    LOAD_DEV(vkBindBufferMemory);
    LOAD_DEV(vkCreateDescriptorPool);
    LOAD_DEV(vkAllocateDescriptorSets);
    LOAD_DEV(vkUpdateDescriptorSets);
    LOAD_DEV(vkCreateCommandPool);
    LOAD_DEV(vkAllocateCommandBuffers);
    LOAD_DEV(vkBeginCommandBuffer);
    LOAD_DEV(vkCmdBindPipeline);
    LOAD_DEV(vkCmdBindDescriptorSets);
    LOAD_DEV(vkCmdDispatch);
    LOAD_DEV(vkEndCommandBuffer);
    LOAD_DEV(vkQueueSubmit);
    LOAD_DEV(vkQueueWaitIdle);

    VkQueue queue;
    vkGetDeviceQueue(device, qIdx, 0, &queue);

    size_t spvSize = 0;
    uint32_t* spvCode = read_spv(argv[2], &spvSize);
    if (!spvCode) { fprintf(stderr, "NO_SPV\n"); return 8; }

    VkShaderModuleCreateInfo smInfo = { .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = spvSize, .pCode = spvCode };
    VkShaderModule shader;
    vkCreateShaderModule(device, &smInfo, NULL, &shader);

    VkDescriptorSetLayoutBinding bind = { .binding = 0, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .descriptorCount = 1, .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT };
    VkDescriptorSetLayoutCreateInfo dslInfo = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 1, .pBindings = &bind };
    VkDescriptorSetLayout dsl;
    vkCreateDescriptorSetLayout(device, &dslInfo, NULL, &dsl);

    VkPipelineLayoutCreateInfo plInfo = { .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &dsl };
    VkPipelineLayout pipeLayout;
    vkCreatePipelineLayout(device, &plInfo, NULL, &pipeLayout);

    VkComputePipelineCreateInfo cpInfo = {
        .sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = shader, .pName = "main" },
        .layout = pipeLayout
    };
    VkPipeline pipeline;
    if (vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &cpInfo, NULL, &pipeline) != VK_SUCCESS) { fprintf(stderr, "PIPE_FAIL\n"); return 9; }

    uint32_t numElements = 65536;
    VkBufferCreateInfo bufInfo = { .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = numElements * sizeof(float), .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT };
    VkBuffer buffer;
    vkCreateBuffer(device, &bufInfo, NULL, &buffer);

    VkMemoryRequirements memReq;
    vkGetBufferMemoryRequirements(device, buffer, &memReq);
    VkPhysicalDeviceMemoryProperties memProps;
    vkGetPhysicalDeviceMemoryProperties(physDev, &memProps);
    uint32_t memType = 0;
    for (uint32_t i = 0; i < memProps.memoryTypeCount; i++) {
        if ((memReq.memoryTypeBits & (1 << i)) && (memProps.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)) {
            memType = i; break;
        }
    }
    VkMemoryAllocateInfo allocInfo = { .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = memReq.size, .memoryTypeIndex = memType };
    VkDeviceMemory mem;
    vkAllocateMemory(device, &allocInfo, NULL, &mem);
    vkBindBufferMemory(device, buffer, mem, 0);

    VkDescriptorPoolSize poolSize = { .type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .descriptorCount = 1 };
    VkDescriptorPoolCreateInfo dpInfo = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO, .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &poolSize };
    VkDescriptorPool dPool;
    vkCreateDescriptorPool(device, &dpInfo, NULL, &dPool);

    VkDescriptorSetAllocateInfo dsAlloc = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, .descriptorPool = dPool, .descriptorSetCount = 1, .pSetLayouts = &dsl };
    VkDescriptorSet dSet;
    vkAllocateDescriptorSets(device, &dsAlloc, &dSet);

    VkDescriptorBufferInfo dBufInfo = { .buffer = buffer, .offset = 0, .range = VK_WHOLE_SIZE };
    VkWriteDescriptorSet write = { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = dSet, .dstBinding = 0, .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = &dBufInfo };
    vkUpdateDescriptorSets(device, 1, &write, 0, NULL);

    VkCommandPoolCreateInfo cmdPInfo = { .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .queueFamilyIndex = qIdx };
    VkCommandPool cmdPool;
    vkCreateCommandPool(device, &cmdPInfo, NULL, &cmdPool);

    VkCommandBufferAllocateInfo cmdAlloc = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = cmdPool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1 };
    VkCommandBuffer cmd;
    vkAllocateCommandBuffers(device, &cmdAlloc, &cmd);

    VkCommandBufferBeginInfo beginInfo = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
    vkBeginCommandBuffer(cmd, &beginInfo);
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
    vkCmdBindDescriptorSets(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, pipeLayout, 0, 1, &dSet, 0, NULL);
    vkCmdDispatch(cmd, numElements / 64, 1, 1);
    vkEndCommandBuffer(cmd);

    VkSubmitInfo submit = { .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cmd };

    for (int i = 0; i < 3; i++) {
        vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE);
        vkQueueWaitIdle(queue);
    }

    int runs = 20;
    double t0 = now_ms();
    for (int i = 0; i < runs; i++) {
        if (vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE) != VK_SUCCESS) return 10;
        vkQueueWaitIdle(queue);
    }
    double avg_ms = (now_ms() - t0) / runs;

    uint32_t major = VK_API_VERSION_MAJOR(props.apiVersion);
    uint32_t minor = VK_API_VERSION_MINOR(props.apiVersion);
    uint32_t patch = VK_API_VERSION_PATCH(props.apiVersion);

    printf("OK|%u.%u.%u|%u|%.2f|%s\n", major, minor, patch, extCount, avg_ms, props.deviceName);
    return 0;
}
